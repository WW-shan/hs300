#!/usr/bin/env python3
"""R693: decompose four published candidate-minus-K7 training differences."""

import argparse
import importlib
import json
import multiprocessing
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from pathlib import Path

import research_r688_trade_attribution as prior
import research_r692_industry_attribution as industry

RESEARCH_ID = "R693"
RESEARCH_TYPE = "attribution"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r693_trade_drag_preregistration.json"
)
RUNNER = "scripts/research_r693_trade_drag.py"
PLAN = "docs/research-audits/2026-12-14-r693-trade-drag-plan.md"
ROOT, DIRECTORY = prior.ROOT, prior.DIRECTORY
PREREG = ROOT / RESEARCH_PREREGISTRATION
WINDOWS = ("train", "f3")
FILES = {
    "R673A": industry.prior.CONTROL_RESULT,
    **{r: industry.SOURCES[r] for r in industry.SEEN},
    "R692": "r692_industry_attribution_result.json",
}
LIMITS = [
    "事后解释已读行业和股票差额，窗口重叠且共用 K7。毛拖累不代表可独立避免的损失。",
    "固定当前 283 只，历史截止 2026-11-05，有幸存者、行业和财务重建及选择偏差。",
    "仅本地历史重放，不重选、不激活，不生成订单或纸面目标。",
]


def sources(rid):
    if rid == "R673A":
        _, pre, rows, _ = prior._source(ROOT, rid)
        return pre, {w: rows[w] for w in WINDOWS}
    path = ROOT / DIRECTORY / FILES[rid]
    result = industry.prior._load(path)
    digest, raw = prior._read_verified_sidecar(
        path.with_name(path.name.replace("_result", "_preregistration"))
    )
    pre = json.loads(raw)
    if not (
        pre["research_id"] == rid == result["research_id"]
        and result["preregistration_sha256"] == digest
        and pre["runner_sha256"]
        == result["runner_sha256"]
        == prior.sha256_file(ROOT / pre["runner"])
        and pre["parameters"] == result["metrics"]["design"]
    ):
        raise RuntimeError("R693 source drift")
    variant, runs = industry.prior._candidate_runs(
        result, prior.recovery.base.CONTROL_VARIANT
    )
    return pre, {w: runs[variant, w, "2x"] for w in WINDOWS}


def design():
    hashes = {
        r: industry.prior._sidecar(ROOT / DIRECTORY / name) for r, name in FILES.items()
    }
    digests = list(hashes.values())
    records = {}
    for path in [
        PLAN,
        "backend/tests/test_research_r693_trade_drag.py",
        prior.RUNNER,
        industry.RUNNER,
        industry.prior.RUNNER,
    ]:
        hashes[path] = prior.sha256_file(ROOT / path)
    for rid in ("R673A", *industry.SEEN):
        pre, rows = sources(rid)
        hashes[rid + "_preregistration"] = prior.json_digest(pre)
        for w, row in rows.items():
            prior._manifest(ROOT, row)
            key = f"{rid}|{w}|2x"
            hashes[key] = row["manifest_sha256"]
            records[key] = {
                k: row[k]
                for k in ("run_id", "manifest_sha256", "variant", "trade_count")
            }
    plan = prior._declaration(hashes, records, digests)
    return prior.ResearchPreregistration.model_validate(
        {
            **plan,
            "research_id": RESEARCH_ID,
            "research_type": RESEARCH_TYPE,
            "runner": RUNNER,
            "runner_sha256": prior.sha256_file(ROOT / RUNNER),
            "question": "R690 和 R691 训练净差中，错过 K7 的盈利交易是否最常构成最大毛拖累？",
            "hypothesis": "四组中至少三组移除盈利严格超过新增亏损和共同建仓负差各自的绝对额。",
            "data_source": "frozen R673A, R690, R691 paths and R692 industry totals",
            "parameters": {
                "windows": list(WINDOWS),
                "source_runs": records,
                "source_result_hashes": digests,
                "standard_validation": plan["parameters"]["standard_validation"],
                "plan": PLAN,
                "trade_key": ["symbol", "entry_date"],
                "amount_unit": "CNY cents",
                "selection": False,
                "blind": False,
            },
            "gates": {**plan["gates"], "replay_count": 6},
            "falsification_checks": [
                *plan["falsification_checks"],
                "Fewer than three strict leads falsifies the hypothesis.",
            ],
        }
    ).model_dump(mode="json")


def replay(rid, execute):
    pre, rows = sources(rid)
    if rid == "R673A":
        engine = prior.recovery.base
        loaded = engine._load_prepared(ROOT)
        # R673A used an older cache wrapper. R690 binds the shared current one.
        cache_hash = sources("R690")[0]["input_hashes"]["current_members"]
        prior._check_prepared(loaded, pre, rid, cache_hash)
        variant = engine.CONTROL_VARIANT
    else:
        module = importlib.import_module(
            {
                "R690": "research_r690_peer_accrual_improvement",
                "R691": "research_r691_peer_amount_resilience",
            }[rid]
        )
        engine = module.engine
        loaded = module._load_candidate_prepared()
        (module if rid == "R690" else module.base).preflight(loaded)
        variant = engine.CANDIDATE_VARIANT

    industries = loaded["runtime_fixed"]["industries"]
    service = loaded["service"]
    trades_by_window = {}
    for window in WINDOWS:
        row = rows[window]
        if (row["variant"], row["window"], row["cost"]) != (variant, window, "2x"):
            raise RuntimeError(f"R693 source mismatch {rid}/{window}")
        manifest = prior._manifest(ROOT, row)
        config = engine._config_for(loaded, variant, window, "2x")
        prepared = loaded["prepared_by_window"][window]
        effective = service._config_to_dict(config)
        effective["params"] = service._normalize_params(
            config.params, service.strategy_engine.get(config.strategy_id)
        )
        if rid == "R673A":
            checks = engine._typed_config_checks(
                config, engine.variant_specs()[0], window, "2x"
            )
        else:
            checks = engine._config_checks(config, prepared, window, "2x", service)
            checks["scores"] = loaded["score_binding"][window] == row["score_binding"]
        if (
            not all(checks.values())
            or effective != manifest["config"]
            or prior.json_digest(effective) != manifest["config_sha256"]
            or effective["params"]["industry_by_symbol"] != industries
            or prepared.signature != service._matrix_prepare_signature(config)
        ):
            raise RuntimeError(f"R693 execution binding drift {rid}/{window}")
        if not execute:
            continue
        result = service.run(
            config,
            prepared=prepared,
            result_policy=prior.BacktestResultPolicy(include_monte_carlo=False),
        )
        trades = prior._checked_trades(result, row, loaded["p5"]._select_stats)
        if not all(
            prior.recovery.replay_checks(
                manifest, result, row["stats"], trades
            ).values()
        ):
            raise RuntimeError(f"R693 replay summary mismatch {rid}/{window}")
        prior.r669._validate_duration_calendar(
            trades, prepared=prepared, label=f"{rid}/{window}"
        )
        prior._profile(trades)
        trades_by_window[window] = trades
    return industries, trades_by_window


def cents(amount):
    return round(amount * 100)


def totals(trades, industries=None):
    values = Counter()
    for t in trades:
        symbol = t["symbol"]
        values[industries[symbol] if industries is not None else symbol] += cents(
            t["pnl_amount"]
        )
    return dict(values)


def bridge(control, candidate):
    match = prior.r669.align_trade_sets(control, candidate)
    if match["status"] != "aligned":
        raise ValueError("ambiguous trade")
    delta = cents(
        prior._profile(candidate)["net_pnl"] - prior._profile(control)["net_pnl"]
    )
    shared = totals(control).keys() & totals(candidate).keys()
    groups = {}
    drag, offset = {}, {}

    def record(group, value, loss, gain):
        counts = groups.setdefault(group, [0, 0])
        counts[0] += 1
        counts[1] += value
        drag[loss] = drag.get(loss, 0) + max(-value, 0)
        offset[gain] = offset.get(gain, 0) + max(value, 0)

    for a, b in match["common"]:
        group = "common_same" if a["exit_date"] == b["exit_date"] else "common_changed"
        record(
            group,
            cents(b["pnl_amount"]) - cents(a["pnl_amount"]),
            "common_loss",
            "common_gain",
        )
    for side, sign, loss, gain in [
        ("added", 1, "added_loss", "added_profit"),
        ("removed", -1, "missed_profit", "avoided_loss"),
    ]:
        for t in match[side]:
            record(
                side + ("_shared" if t["symbol"] in shared else "_unique"),
                sign * cents(t["pnl_amount"]),
                loss,
                gain,
            )
    if delta != sum(offset.values()) - sum(drag.values()):
        raise RuntimeError("R693 cents mismatch")
    return dict(
        delta=delta,
        drag=drag,
        offset=offset,
        groups=groups,
        missed_largest=drag.get("missed_profit", 0)
        > max(drag.get("common_loss", 0), drag.get("added_loss", 0)),
    )


def compare(rid, w, control, candidate, industries, expected):
    metrics = industry.prior._load(ROOT / DIRECTORY / FILES[rid])["metrics"]
    profiles = metrics["risk_return"]["profiles" if w == "train" else "fold_profiles"]
    sides = []
    for side, trades in [("control", control), ("candidate", candidate)]:
        profile = profiles[metrics["design"][side + "_variant"]][w]["2x"]
        for label, mapping in [("symbol", None), ("industry", industries)]:
            rows = profile["concentration_diagnostics"][label]["rows"]
            if totals(trades, mapping) != {r["key"]: cents(r["net_pnl"]) for r in rows}:
                raise RuntimeError(f"R693 {side} {label} mismatch")
        sides.append(totals(trades, industries))
    a, b = sides
    if {k: b.get(k, 0) - a.get(k, 0) for k in a.keys() | b.keys()} != {
        k: cents(v) for k, v in expected.items()
    }:
        raise RuntimeError("R693 R692 industry mismatch")
    worst = {}
    for name in industry.worst(expected):
        worst[name] = bridge(
            *[
                [t for t in trades if industries[t["symbol"]] == name]
                for trades in (control, candidate)
            ]
        )
    return dict(id=rid, window=w, overall=bridge(control, candidate), worst=worst)


def report(rows, n):
    lines = [
        "# R693 训练交易毛拖累与抵消",
        "",
        f"四组中有 {n} 组错过盈利构成最大毛拖累，"
        + ("支持" if n >= 3 else "不支持")
        + "至少三组的假设。仅全组合参与计数。金额为元，前三列损益项为拖累绝对值，后三项为抵消额。",
        "",
        "| 研究 | 窗口 | 范围 | 错过盈利 | 新增亏损 | 共同负差 | 避免亏损 | 新增盈利 | 共同正差 | 净差 |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in rows:
        for scope, data in {"全组合": row["overall"], **row["worst"]}.items():
            parts = {**data["drag"], **data["offset"]}
            values = [
                parts.get(k, 0)
                for k in (
                    "missed_profit",
                    "added_loss",
                    "common_loss",
                    "avoided_loss",
                    "added_profit",
                    "common_gain",
                )
            ]
            lines.append(
                "| "
                + " | ".join(
                    [
                        row["id"],
                        row["window"],
                        scope,
                        *[f"{v / 100:,.2f}" for v in [*values, data["delta"]]],
                    ]
                )
                + " |"
            )
    return "\n".join(
        [
            *lines,
            "",
            "共同建仓按股票和建仓日匹配。退出日、仓位和费用均可能改变。JSON 的 groups 为笔数和带符号差额（分），shared 表示双方均交易过该股。",
            "",
            *LIMITS,
            "",
        ]
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group(required=True)
    for name in ("design-check", "freeze-preregistration", "preflight", "run"):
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
        digest, raw = prior._read_verified_sidecar(PREREG)
        frozen = json.loads(raw)
        if {**plan, "created_at": frozen["created_at"]} != frozen:
            raise RuntimeError("R693 design drift")
    if args.design_check or args.freeze_preregistration:
        print(plan["gates"])
        return
    paths = {}
    for rid in ("R673A", *industry.SEEN):
        with ProcessPoolExecutor(
            1, mp_context=multiprocessing.get_context("spawn")
        ) as pool:
            mapping, paths[rid] = pool.submit(replay, rid, args.run).result()
        if rid == "R673A":
            industries = mapping
        elif industries != mapping:
            raise RuntimeError("R693 industry map changed")
        print(rid, "verified", flush=True)
    if not args.run:
        return
    previous = industry.prior._load(ROOT / DIRECTORY / FILES["R692"])["metrics"][
        "rounds"
    ]
    expected = {r["id"]: r["delta_cny"] for r in previous}
    rows = [
        compare(rid, w, paths["R673A"][w], paths[rid][w], industries, expected[rid][w])
        for rid in industry.SEEN
        for w in WINDOWS
    ]
    n = sum(r["overall"]["missed_largest"] for r in rows)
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
                "missed_largest_count": n,
                "supported": n >= 3,
            },
            "source_result_hashes": params["source_result_hashes"],
            "known_limits": LIMITS,
            "negative_knowledge": [
                "Gross contributions overlap in calendar time and cannot justify industry exclusions."
            ],
        }
    )
    published = prior.publish_research_artifacts(
        ROOT / "data",
        preregistration_path=PREREG,
        result=result,
        markdown=report(rows, n),
        operation="r693_trade_drag_published",
    )
    print(published.ledger_record_id, published.result_sha256)


if __name__ == "__main__":
    main()
