#!/usr/bin/env python3
"""R710 repeats R708 with opening resources fixed and reconciles the old trades."""

import argparse
import csv
import hashlib
import importlib.util
import io
import json
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import research_r709_opening_capacity as capacity

ROOT, prior, source = capacity.ROOT, capacity.prior, capacity.source
runtime = source.runtime
RESEARCH_ID = "R710"
RESEARCH_TYPE = "diagnostic_simulation"
PREFIX = "r710_opening_retest"
RUNNER = "scripts/research_r710_opening_retest.py"
PLAN = "docs/research-audits/2026-12-15-r710-opening-retest-plan.md"
RESEARCH_PREREGISTRATION = "data/factor_research/research/r710_opening_retest_preregistration.json"
PREREG = ROOT / RESEARCH_PREREGISTRATION
OLD_REV = "11ec847d13df9e10659c26d878d497f42b33b1ba"
OLD_SHA = "4f613fafd11601855d265be5b44d893b7a73c61e7fb8ef7b2eb0096569fbae67"
SOURCES = {
    source.PREFIX: "e03f7bde30a9372cfae839e538c5573914b75b14d6da88b70cb2cd84bbe6343a",
    "r709_opening_capacity": "186856b5c16b9a5f24310367f23f1b68fb527a150f1d4c09264d3d48baee0ff2",
}
LIMITS = [
    *source.LIMITS[:3],
    "信号日每行业最多 3 只候选，存量无同类上限。R709 口径排除递延及计划退出重叠的止损日。",
    "窗口相互重叠。交易变动含后续持仓和现金路径变化，不能全部归因于当天的开盘缺口。",
    source.LIMITS[-1],
]


def check_runtime(old, new):
    key = "score_weight_implementation"
    digest = new.get(key, {}).get("sha256")
    if (
        old[key]["sha256"] != OLD_SHA
        or not isinstance(digest, str)
        or not re.fullmatch("[0-9a-f]{64}", digest)
        or digest == OLD_SHA
        or {**new, key: {**new[key], "sha256": OLD_SHA}} != old
    ):
        raise ValueError("R710 requires only the simulator runtime digest to change")


def load_inputs():
    """Read the historical static inputs without computing R531's unused ICs."""
    from tivelo_backtest.legacy import simulator

    for key in ("preregistration", "result", "markdown"):
        runtime.verify_sidecar(runtime.r661.R657A_SOURCE_PATHS[key])
    if (
        runtime.r661._published_r657a_runtime_binding()["code_sha256"]
        != runtime.OLD_RUNTIME_CODE_SHA256
    ):
        raise ValueError("R710 R657A runtime receipt drift")
    with runtime.r661._load_r657a_with_published_runtime_receipt():
        loaded = source.previous._load_k7_inputs(lambda: runtime.r657._load_prepared_bindings(ROOT))
    _, pre, _, _ = prior._source(ROOT, "R673A")
    params = pre["parameters"]
    old = params["runtime_code_binding"]
    implementation = Path(simulator.__file__).resolve()
    if (
        implementation != ROOT / runtime.SCORE_WEIGHT_IMPLEMENTATION
        or type(loaded["service"].engine._execution()) is not simulator.LegacySimulator
    ):
        raise ValueError("R710 unexpected Tivelo import")
    current = runtime.runtime_version()
    binding = dict(
        files=current["code_files"],
        required_files=old["required_files"],
        score_weight_implementation=dict(
            path=runtime.SCORE_WEIGHT_IMPLEMENTATION, sha256=runtime.sha256(implementation)
        ),
        **{k: current[k] for k in ("code_sha256", "application", "python", "polars", "numpy")},
    )
    check_runtime(old, binding)
    loaded["current_runtime_binding"] = binding
    # Compare R673A matrix, scores and inputs only after validating the sole runtime change.
    prior._check_prepared(
        loaded,
        {**pre, "parameters": {**params, "runtime_code_binding": binding}},
        "R673A",
        runtime.sha256(ROOT / "data/hs300/current_members.json"),
    )
    return loaded


def prepare(module=source):
    loaded = load_inputs()
    engine = module.engine
    panel = loaded["panel"].join(
        module.margin_panel(loaded["candidate_panel"]),
        on=["date", "symbol"],
        how="left",
        validate="1:1",
    )
    scores = module.score_panel(panel).sort("date", "symbol")
    diag = engine._score_diagnostics(engine._window_rows(scores, *runtime.OUTER_WINDOWS["full"]))
    diag["benchmark_source"] = source.previous._benchmark_binding(loaded["service"])
    diag["raw_factor_sha256"] = source.previous._csv_sha256(
        scores.select("date", "symbol", module.FACTOR_ID)
    )
    prepared, bindings = {}, {}
    for key, original in loaded["prepared_by_window"].items():
        item = loaded["p5"]._extend_prepared_with_panel(original, scores, list(engine.VARIANTS))
        if engine._r630()._prepared_preview(item) != loaded["prepared_matrix"][key]:
            raise ValueError("R710 market matrix drift")
        prepared[key] = item
        bindings[key] = {
            v: engine._r630().array_digest(item.market_data.fields[v]) for v in engine.VARIANTS
        }
    return dict(
        loaded,
        panel=scores,
        prepared_by_window=prepared,
        score_binding=bindings,
        score_diagnostics=diag,
    )


def design(loaded):
    plan = source.design(loaded)
    params = plan["parameters"]
    hashes = plan["input_hashes"]
    loaded["sources"] = {}
    for prefix, expected in SOURCES.items():
        path = PREREG.with_name(prefix + "_preregistration.json")
        pre_sha, raw = prior._read_verified_sidecar(path)
        pre = json.loads(raw)
        digest, raw = prior._read_verified_sidecar(path.with_name(prefix + "_result.json"))
        result = json.loads(raw)
        if (
            digest != expected
            or result["preregistration_sha256"] != pre_sha
            or result["runner_sha256"] != runtime.sha256(ROOT / pre["runner"])
        ):
            raise ValueError(f"R710 frozen source drift: {prefix}")
        metrics = result["metrics"]
        loaded["sources"][prefix] = metrics
        if prefix == source.PREFIX:
            check_runtime(pre["parameters"]["runtime_code_binding"], params["runtime_code_binding"])
            expected_params = dict(
                pre["parameters"], runtime_code_binding=params["runtime_code_binding"]
            )
            if metrics["design"] != pre["parameters"] or plan != dict(
                pre, parameters=expected_params, created_at=plan["created_at"]
            ):
                raise ValueError("R710 R708 design drift")
            for row, spec, sha in zip(
                metrics["runs"], source.run_rows(), params["execution_config_sha256"], strict=True
            ):
                if (
                    any(row[k] != v for k, v in spec.items())
                    or prior._manifest(ROOT, row)["config_sha256"] != sha
                ):
                    raise ValueError("R710 R708 execution drift")
        hashes[prefix + "_preregistration"] = pre_sha
        hashes[prefix + "_result"] = digest
    for name in (
        PLAN,
        source.RUNNER,
        capacity.RUNNER,
        Path(prior.r669.__file__).relative_to(ROOT).as_posix(),
        runtime.SCORE_WEIGHT_IMPLEMENTATION,
        "backend/tests/test_research_r710_opening_retest.py",
    ):
        hashes[name] = runtime.sha256(ROOT / name)
    hashes["r708_simulator_sha256"] = OLD_SHA
    params["source_results"].update(SOURCES)
    params.update(
        plan=PLAN,
        frozen_simulator=dict(revision=OLD_REV, sha256=OLD_SHA),
        attribution=dict(
            old_exact_replays=24,
            opening_resource_checks_2x=14,
            exclude=["scheduled_overlap", "deferred"],
            trade_key=["symbol", "entry_date"],
        ),
    )
    plan.update(
        research_id=RESEARCH_ID,
        runner=RUNNER,
        runner_sha256=runtime.sha256(ROOT / RUNNER),
        question="修正开盘撮合顺序后，R708 两组的交易、风险和低向融资流量增量如何变化？",
        hypothesis="14 条 2x 路径均无可识别的开盘资金和名额缺口。原候选仍按 R708 训练规则独立检验。",
    )
    plan["gates"].update(known_limits=LIMITS)
    plan["falsification_checks"].extend(
        ["任一可识别开盘缺口均反驳修复假设。", "旧路径或 R709 缺口无法复原则停止。"]
    )
    return prior.ResearchPreregistration.model_validate(plan).model_dump(mode="json")


def frozen_simulator():
    """Load only the pinned local blob, under a different name, for attribution."""
    blob = subprocess.check_output(
        ["git", "--no-lazy-fetch", "show", f"{OLD_REV}:{runtime.SCORE_WEIGHT_IMPLEMENTATION}"],
        cwd=ROOT,
    )
    if hashlib.sha256(blob).hexdigest() != OLD_SHA:
        raise ValueError("R710 frozen simulator drift")
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "simulator.py"
        path.write_bytes(blob)
        spec = importlib.util.spec_from_file_location("tivelo_backtest.legacy._r710_frozen", path)
        old = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = old
        try:
            spec.loader.exec_module(old)
        finally:
            sys.modules.pop(spec.name)
    return old


TRADE_FIELDS = (
    "shares",
    "entry_price",
    "entry_value",
    "exit_date",
    "exit_reason",
    "exit_price",
    "exit_value",
    "pnl_amount",
)


def trade_changes(row, before, after):
    aligned = prior.r669.align_trade_sets(before, after)
    match = prior.r669._added_trade_attribution_from_aligned(aligned)
    changed = [(a, b) for a, b in aligned["common"] if any(a[k] != b[k] for k in TRADE_FIELDS)]
    pairs = [("changed", a, b) for a, b in changed]
    pairs.extend(("added", {}, b) for b in aligned["added"])
    pairs.extend(("removed", a, {}) for a in aligned["removed"])
    details = [
        dict(
            variant=row["variant"],
            window=row["window"],
            cost=row["cost"],
            action=action,
            symbol=(a or b)["symbol"],
            entry_date=(a or b)["entry_date"],
            **{
                f"{label}_{key}": trade.get(key)
                for label, trade in (("old", a), ("new", b))
                for key in TRADE_FIELDS
            },
        )
        for action, a, b in pairs
    ]
    return dict(
        **{k: match["counts"][k] for k in ("common", "added", "removed")},
        changed=len(changed),
        common_pnl_delta=match["common"]["net_pnl_delta"],
        added_pnl=match["added"]["net_pnl"],
        removed_pnl=match["removed"]["net_pnl"],
        net_pnl_delta=match["net_pnl_delta"],
    ), details


def compare_capacity(row, expected, before, after):
    if {**{k: row[k] for k in ("variant", "window", "run_id")}, **before} != expected:
        raise ValueError("R710 R709 resource replay drift")
    return dict(
        after, old_deficit_days=before["deficit_days"], old_excluded_dates=before["excluded_dates"]
    )


def formal_run(loaded, row):
    """Observe the actual matcher inputs without changing formal execution."""
    arm, binding = source.execution(loaded, row)
    engine = loaded["service"].engine
    execute = engine.simulate_market_matrix
    observed = []

    def record(matrix, config, *args, **kwargs):
        if (
            config.entry_fill != "open_t+1"
            or config.exit_fill != "open_t+1"
            or abs(config.stop_loss_pct) != 0.12
            or config.max_hold_days != 60
            or config.max_positions != 10
            or config.minute_fill
            or matrix.entry_price is not None
        ):
            raise ValueError("R710 matcher mismatch")
        result = execute(matrix, config, *args, **kwargs)
        observed.append((matrix, config, result.stats["terminal_settlement_count"]))
        return result

    with patch.object(engine, "simulate_market_matrix", record):
        run = arm._formal_run(loaded, row, binding)
    if len(observed) != 1:
        raise ValueError("R710 requires one observed execution per manifest")
    return run, observed[0]


def compare_run(loaded, old, row, run, observed, previous_capacity):
    before, after = (prior._manifest(ROOT, record) for record in (row, run))
    if (
        before["config_sha256"] != after["config_sha256"]
        or before["data"]["sha256"] != after["data"]["sha256"]
    ):
        raise ValueError("R710 execution config or inputs changed")
    matrix, config, settlements = observed
    legacy = old.LegacySimulator().simulate_market_matrix(
        matrix, config, options=old.SimulationOptions(include_monte_carlo=False)
    )
    trades = [loaded["service"]._trade_to_dict(t) for t in legacy.trades]
    curve = legacy.equity_curve
    if (
        runtime.canonical_sha256(curve) != row["curve_sha256"]
        or len(trades) != row["profile"]["trade_count"]
        or source.aligned_profile(dict(curve=curve, trades=trades), loaded["hs300"])
        != row["profile"]
    ):
        raise ValueError(f"R710 R708 replay mismatch {row['run_id']}")
    old_settlements = legacy.stats["terminal_settlement_count"]
    for series, closed, count in (
        (curve, trades, old_settlements),
        (run["curve"], run["trades"], settlements),
    ):
        checks = capacity.settlement_dates(closed, count, str(series[-1]["date"])[:10])
        prior.r669._validate_duration_calendar(
            checks, prepared=loaded["prepared_by_window"][row["window"]], label=row["run_id"]
        )
        prior._profile(checks)
    summary, changes = trade_changes(row, trades, run["trades"])
    comparison = dict(old_run_id=row["run_id"], old_profile=row["profile"], trade_changes=summary)
    if row["cost"] == "2x":
        comparison["opening_capacity"] = compare_capacity(
            row,
            previous_capacity[row["run_id"]],
            capacity.attribute(matrix, curve, trades, config.initial_capital, old_settlements),
            capacity.attribute(
                matrix, run["curve"], run["trades"], config.initial_capital, settlements
            ),
        )
    return comparison, changes


PROFILE_FIELDS = (
    "total_return",
    "annualized_return",
    "annualized_excess",
    "max_drawdown",
    "sharpe",
    "sortino",
    "calmar",
    "avg_win_loss_ratio",
    "profit_factor",
    "win_rate",
    "upside_capture",
    "downside_capture",
    "trade_count",
)


def profile_delta(a, b):
    return {
        k: b[k] - a[k] if a[k] is not None and b[k] is not None else None for k in PROFILE_FIELDS
    }


def increments(rows):
    control = {(r["window"], r["cost"]): r for r in rows if r["variant"] == source.CONTROL}
    result = []
    for row in rows:
        if row["variant"] == source.CANDIDATE:
            base = control[row["window"], row["cost"]]
            old = profile_delta(base["old_profile"], row["old_profile"])
            new = profile_delta(base["profile"], row["profile"])
            result.append(
                dict(
                    window=row["window"],
                    cost=row["cost"],
                    old=old,
                    new=new,
                    delta=profile_delta(old, new),
                )
            )
    return result


def report(metrics, old):
    base = source.report(metrics).split("\n- " + source.LIMITS[0])[0]
    lines = [
        base.replace("# R708 月末单日融资买入占比", "# R710 开盘资源修正后复测 R708").rstrip(),
        "",
        "## 新旧路径对照",
        "",
        "各列按 R708 → R710 排列。共同交易按股票、开仓日配对，变动包括数量、成交额、价格及退出变化。",
        "单笔差异见 [交易明细]("
        + metrics["trade_changes"]["path"]
        + ")。净损益差单位为元，含交易成本。",
        "",
        "| 组合 | 窗口 | 成本 | 年化 | 年化超额 | 最大回撤 | 新增/移除/变动 | 净损益差 |",
        "|---|---|---|---:|---:|---:|---:|---:|",
    ]
    for row in metrics["runs"]:
        cells = ["对照" if row["variant"] == source.CONTROL else "融资", row["window"], row["cost"]]
        cells.extend(
            f"{row['old_profile'][k]:.2%} → {row['profile'][k]:.2%}"
            for k in ("annualized_return", "annualized_excess", "max_drawdown")
        )
        t = row["trade_changes"]
        cells.extend([f"{t['added']}/{t['removed']}/{t['changed']}", f"{t['net_pnl_delta']:+,.2f}"])
        lines.append("| " + " | ".join(cells) + " |")
    lines.extend(
        [
            "",
            "## 融资候选相对对照增量",
            "",
            "| 研究 | 三折平均年化超额差 | 三折复合收益差 | 连续训练年化超额差 |",
            "|---|---:|---:|---:|",
        ]
    )
    for label, item in (("R708", old), ("R710", metrics)):
        p = item["selection"]["points"][0]
        lines.append(
            f"| {label} | {p['mean_incremental_excess_annual']:+.4%} | {p['compounded_incremental_return']:+.4%} | {item['train_comparison']['continuous']['annual_excess_delta']:+.4%} |"
        )
    lines.extend(
        [
            "",
            "| 窗口 | 成本 | 旧年化超额差 | 新年化超额差 | 增量变化 | 回撤差变化 |",
            "|---|---|---:|---:|---:|---:|",
        ]
    )
    for r in metrics["increments"]:
        lines.append(
            f"| {r['window']} | {r['cost']} | {r['old']['annualized_excess']:+.4%} | {r['new']['annualized_excess']:+.4%} | {r['delta']['annualized_excess']:+.4%} | {r['delta']['max_drawdown']:+.4%} |"
        )
    lines.extend(
        [
            "",
            "## 2x 开盘资源核对",
            "",
            "| 组合 | 窗口 | 缺口日（旧 → 新） | 新资金/仓位缺口日 | 旧排除日 | 新排除日 |",
            "|---|---|---:|---:|---|---|",
        ]
    )
    for row in metrics["runs"]:
        if row["cost"] == "2x":
            c = row["opening_capacity"]
            arm = "对照" if row["variant"] == source.CONTROL else "融资"
            lines.append(
                f"| {arm} | {row['window']} | {c['old_deficit_days']} → {c['deficit_days']} | {c['cash_days']}/{c['slot_days']} | {', '.join(c['old_excluded_dates']) or '无'} | {', '.join(c['excluded_dates']) or '无'} |"
            )
    return "\n".join([*lines, "", *["- " + limit for limit in LIMITS], ""])


def trade_csv(changes):
    fieldnames = [
        "variant",
        "window",
        "cost",
        "action",
        "symbol",
        "entry_date",
        *[f"{side}_{field}" for side in ("old", "new") for field in TRADE_FIELDS],
    ]
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames, lineterminator="\n")
    writer.writeheader()
    writer.writerows(changes)
    return buffer.getvalue().encode()


def study(loaded, plan, digest):
    benchmark = runtime.base._r644()._r554()
    loaded.update(
        hs300=benchmark._load_hs300_returns(loaded["service"]),
        equal_weight=benchmark._load_equal_weight_returns(loaded["candidate_panel"]),
    )
    previous = loaded["sources"][source.PREFIX]
    previous_capacity = {r["run_id"]: r for r in loaded["sources"]["r709_opening_capacity"]["rows"]}
    old = None
    runs, public, changes = {}, [], []
    engine = source.engine
    for row, frozen in zip(source.run_rows(), previous["runs"], strict=True):
        run, observed = formal_run(loaded, row)
        if old is None:
            old = frozen_simulator()
        comparison, details = compare_run(loaded, old, frozen, run, observed, previous_capacity)
        changes.extend(details)
        profile = source.aligned_profile(run, loaded["hs300"])
        run["metrics"] = {
            "excess_hs300_annual": profile["annualized_excess"],
            "excess_sharpe": profile["excess_sharpe"],
        }
        run["stats"].update(
            total_return=profile["total_return"],
            annual_return=profile["annualized_return"],
            max_drawdown=profile["max_drawdown"],
        )
        runs["|".join(row[k] for k in ("variant", "window", "cost"))] = run
        public.append(
            {
                **row,
                **{
                    k: run[k]
                    for k in ("run_id", "manifest_path", "manifest_sha256", "formal_evidence")
                },
                "profile": profile,
                "profile_delta": profile_delta(frozen["profile"], profile),
                **comparison,
                "curve_sha256": runtime.canonical_sha256(run["curve"]),
                "trades_sha256": runtime.canonical_sha256(run["trades"]),
            }
        )
    checked = [r["opening_capacity"] for r in public if r["cost"] == "2x"]
    if len(checked) != 14 or any(
        len({r[k] for r in public}) != 24 for k in ("manifest_sha256", "run_id")
    ):
        raise ValueError("R710 incomplete run grid")
    point = engine.aggregate_fold_point(runs)
    selection = source.adapter.select_candidate_increment(point)
    validation = engine.validation_confirmation(selection, runs)
    adapter = source.history._private_adapter()
    adapter.PREFIX, adapter.VARIANTS = PREFIX, engine.VARIANTS
    adapter.engine, adapter.selection_protocol = engine, source.selection_protocol
    receipt, attachments = adapter._analysis(runs, selection)
    name, data = PREFIX + "_trade_changes.csv", trade_csv(changes)
    metrics = dict(
        design=plan["parameters"],
        runs=public,
        selection=selection,
        validation_confirmation=validation,
        standard_validation=receipt,
        # R690's comparison helper looks up its own control and candidate names.
        train_comparison=source.history._train_comparison(
            {
                f"{key}|train|2x": runs[f"{variant}|train|2x"]
                for key, variant in zip(
                    source.history.engine.VARIANTS, engine.VARIANTS, strict=True
                )
            },
            point,
        ),
        increments=increments(public),
        trade_changes=dict(path=name, sha256=hashlib.sha256(data).hexdigest(), rows=len(changes)),
    )
    gates = dict(
        new_formal_run_count=24,
        reused_manifest_count=0,
        exact_old_replays=24,
        opening_checks_2x=14,
        no_observed_deficits=all(c["deficit_days"] == 0 for c in checked),
        selected_variant=selection["selected_variant"],
        active_version=None,
        validation_status=validation["status"],
        validation_confirmed=validation["validation_confirmed"],
        not_run_as_confirmation=validation["not_run_as_confirmation"],
    )
    result = engine.ResearchResultEnvelope(
        research_id=RESEARCH_ID,
        research_type=RESEARCH_TYPE,
        runner=RUNNER,
        runner_sha256=plan["runner_sha256"],
        preregistration_sha256=digest,
        generated_at=datetime.now().astimezone(),
        conclusion="diagnostic_only",
        metrics=metrics,
        gate_results=gates,
        source_result_hashes=list(plan["parameters"]["source_results"].values()),
        known_limits=LIMITS,
        negative_knowledge=["单日融资流量无法识别投资动机。不得按结果反选方向、阈值或权重。"],
        output_policy=runtime.output_policy(),
    )
    return engine.publish_research_artifacts(
        ROOT / "data",
        preregistration_path=PREREG,
        result=result,
        markdown=report(metrics, previous),
        operation=PREFIX + "_published",
        attachments=[*attachments, (name, data)],
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    for action in ("binding-check", "freeze-preregistration", "preflight", "run"):
        group.add_argument("--" + action, action="store_true")
    args = parser.parse_args(argv)
    if args.run or args.preflight:
        digest, raw = prior._read_verified_sidecar(PREREG)
        frozen = json.loads(raw)
        if args.run and any(
            PREREG.with_name(PREFIX + suffix).exists()
            for suffix in ("_result.json", "_attempt.json")
        ):
            raise FileExistsError("R710 has a result or attempt")
    loaded = prepare()
    plan = design(loaded)
    if args.run or args.preflight:
        if {**plan, "created_at": frozen["created_at"]} != frozen:
            raise ValueError("R710 binding drift")
        if args.run:
            try:
                publication = study(loaded, frozen, digest)
            except Exception as exc:
                if not PREREG.with_name(PREFIX + "_result.json").exists():
                    attempt = dict(
                        research_id=RESEARCH_ID,
                        status="attempt_1_failed_before_result_publication",
                        error=str(exc),
                        runner_sha256=frozen["runner_sha256"],
                        preregistration_sha256=digest,
                        impact={"result_published": False},
                    )
                    source.engine._write_immutable(
                        PREREG.with_name(PREFIX + "_attempt.json"), json.dumps(attempt).encode()
                    )
                raise
            print(publication.ledger_record_id, publication.result_sha256)
            return
    if args.freeze_preregistration:
        source.engine._write_immutable(
            PREREG,
            (
                json.dumps(plan, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
                + "\n"
            ).encode(),
        )
    print(RESEARCH_ID, plan["parameters"]["score_fingerprint"], len(source.run_rows()))


if __name__ == "__main__":
    main()
