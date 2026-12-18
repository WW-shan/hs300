"""R804C fixed-pool conditional impacts. Preparation never calls a matcher."""

from __future__ import annotations

import argparse
import json
import subprocess
from datetime import date, datetime, timezone
from pathlib import Path

import preflight_r802_signal_equivalence as axis
import preflight_r803_real_inputs as real
import r804_replay as replay
import research_r714_financial_correction_replay as base
import research_r798_hs300_total_return_official as official
import research_r804_execution_macro_impact as design
import research_factor_increment_p5 as p5
from app.backtest.evidence import json_digest
from app.backtest.strategy import StrategyBacktestConfig
from app.factor_research.extended_parameter_data import (
    versioned_ext_factor_dataset_root,
)
from app.factor_research.research_contract import ResearchPreregistration

ROOT = Path(__file__).resolve().parents[1]
RESEARCH_TYPE = "diagnostic_simulation"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r804c_conditional_impact_preregistration.json"
)
PREREG = ROOT / RESEARCH_PREREGISTRATION
RUNNER = "scripts/research_r804c_conditional_impact.py"
ARMS = {
    "legacy": (axis.CONTROL, axis.CANDIDATE),
    "current": (axis.CONTROL, axis.CANDIDATE),
    "past252": (axis.CANDIDATE,),
}


def source_path(row):
    return ROOT / "data/backtest_runs" / (row["old_replay_binding"]["run_id"] + ".json")


def restore_config(service, row):
    expected = row["old_replay_binding"]
    path = source_path(row)
    replay.verify_frozen_manifest(path, expected["manifest_sha256"])
    manifest = json.loads(path.read_bytes())
    c = manifest["config"]
    config = StrategyBacktestConfig(
        **{
            k: date.fromisoformat(c[k]) if k in ("start", "end") else c[k]
            for k in StrategyBacktestConfig.__dataclass_fields__
            if k in c
        }
    )
    effective = service._config_to_dict(config)
    effective["params"] = service._normalize_params(
        config.params, service.strategy_engine.get(config.strategy_id)
    )
    if (
        manifest["run_id"] != expected["run_id"]
        or config.hs300
        or json_digest(effective) != expected["config_sha256"]
        or manifest["config_sha256"] != expected["config_sha256"]
    ):
        raise ValueError("source configuration drift")
    return config


def score_panels(report):
    runtime = axis._runtime(ROOT)
    meta, prices, factors, snapshot, holders, macro, data = real._load_inputs(
        ROOT, runtime
    )
    old, new, _ = real._gate_frames(macro, meta["pairs"], runtime)
    raw = axis._raw_inputs(prices, factors, snapshot, holders, ROOT, runtime)
    panels = {}
    for tag, gate in [("", old), ("_past252", new)]:
        panel = axis.materialize_scores(raw, gate, runtime)
        for field in ARMS["legacy"]:
            if (
                axis.array_digest(panel[field].to_numpy())
                != report["fingerprints"]["score_sha256"][field + tag]
            ):
                raise ValueError("score drift against live macro preflight")
        panels[tag] = panel
    return panels, meta["symbols"]


def prepare():
    studies = design.preregistration_payloads(ROOT)
    report = real.build_report(ROOT)
    if not report["r714_control_unchanged"] or any(
        not check["shape_equal"]
        or check["changed_finite_values"]
        or check["finite_mask_changes"]
        for fields in report["prefixes"].values()
        for check in fields.values()
    ):
        raise ValueError("control or prefix drift")
    ext = versioned_ext_factor_dataset_root(ROOT / "data")
    report["input_bindings"]["ext_path"] = ext.relative_to(ROOT).as_posix()
    report["input_bindings"]["extended_factor_and_macro_dataset"]["dataset_id"] = (
        ext.parent.name
    )
    panels, symbols = score_panels(report)
    service = p5.portfolio._service()
    configs, matrices, bindings = {}, {}, {}
    specs = [s["parameters"] for s in studies.values()]
    rows = [row for s in specs for row in s["run_plan"]]
    for row in rows:
        field, w, cost = row["variant"], row["window"], row["cost"]
        cfg = restore_config(service, row)
        if cfg.symbols != symbols:
            raise ValueError("fixed members changed")
        configs[field, w, cost] = cfg
        if w in bindings:
            continue
        seed = service.prepare_matrix_optimization([cfg])
        market = seed.market_data
        expected = specs[0]["prepared_matrix_binding"]
        if base.r630._prepared_preview(seed) != expected["windows"][w]:
            raise ValueError(f"geometry drift {w}")
        binds = {
            k: axis.array_digest(getattr(market, k))
            for k in (
                "open",
                "high",
                "low",
                "close",
                "volume",
                "tradable",
                "limit_up_locked",
                "limit_down_locked",
            )
        }
        binds.update({k: axis.array_digest(v) for k, v in market.fields.items()})
        for suffix, panel in panels.items():
            item = p5._extend_prepared_with_panel(seed, panel, list(ARMS["legacy"]))
            matrices[w, suffix] = item
            for source, f in zip(("r714", "r775"), ARMS["legacy"], strict=True):
                digest = axis.array_digest(item.market_data.fields[f])
                if (not suffix or f == axis.CONTROL) and digest != expected[
                    "score_binding"
                ][source][w][f]:
                    raise ValueError(f"frozen score mismatch {w} {f}")
                binds[f + suffix] = digest
        bindings[w] = binds
    if len(configs) != 24 or len(bindings) != 7:
        raise ValueError("incomplete source grid")
    return studies, report, bindings, service, configs, matrices, rows


def grid(rows):
    plan = [
        (arm, row)
        for arm, fields in ARMS.items()
        for row in rows
        if row["variant"] in fields
    ]
    windows = {
        "2x": ["f1", "f2", "f3", "train", "validation", "recent", "full"],
        "3x": ["train", "validation", "recent", "full"],
        "5x": ["full"],
    }
    expected = {
        (arm, field, w, c)
        for arm, fields in ARMS.items()
        for field in fields
        for c, ws in windows.items()
        for w in ws
    }
    if (
        len(rows) != 24
        or len(plan) != 60
        or {(arm, r["variant"], r["window"], r["cost"]) for arm, r in plan} != expected
    ):
        raise ValueError("conditional grid drift")
    return plan


def payload(prepared):
    from copy import deepcopy

    studies, report, bindings, service, _, _, rows = prepared
    p = deepcopy(studies[design.T_ID])
    params = p["parameters"]
    lines = grid(rows)
    p.update(
        research_id="R804C",
        runner=RUNNER,
        runner_sha256=design._sha256(ROOT / RUNNER),
        created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        question="原评分下修复撮合的影响多大？固定新撮合后严格过去宏观阈值的增量如何？",
        hypothesis="受阻退出与末端持仓估值可能改变成交和收益。门控校准只改变增强候选，不预设方向。",
        gates={
            "active_version": None,
            "planned_execution_count": len(lines),
            "exact_legacy_before_current": 24,
            "known_limits": [
                *design.LIMITS[:3],
                design.LIMITS[-1],
                "宏观为 reconstruction_proxy。旧端使用固定 Git 对象，manifest 记录宿主运行时，每条结果另记实际模拟器摘要。",
            ],
        },
    )
    p["execution"].update(cost_stress_multiplier=3.0, cost_warning_multiplier=5.0)
    runtime = base.r710.runtime.runtime_version()
    params.update(
        sources=["R714", "R775"],
        axis=["terminal", "macro"],
        comparison={
            s["parameters"]["axis"]: s["parameters"]["comparison"]
            for s in studies.values()
        },
        run_status="requires_verified_push",
        planned_execution_count=len(lines),
        run_plan=[dict(row, arm=arm) for arm, row in lines],
        execution_config_sha256={
            r["old_replay_binding"]["run_id"]: r["old_replay_binding"]["config_sha256"]
            for r in rows
        },
        runtime_code_binding={
            "files": runtime["code_files"],
            "versions": {
                k: runtime[k] for k in ("application", "python", "numpy", "polars")
            },
            "actual_matcher_sha256": {
                arm: p["input_hashes"][
                    "legacy_simulator_sha256"
                    if arm == "legacy"
                    else "current_simulator_sha256"
                ]
                for arm in ARMS
            },
            "code_sha256": runtime["code_sha256"],
            "matcher_path": replay.OLD_SIMULATOR_PATH,
            "legacy_revision": replay.OLD_SIMULATOR_REV,
        },
        real_preflight=report,
        matrix_fields=bindings,
        score_binding_sha256=report["fingerprints"]["score_sha256"],
    )
    params["comparison"]["corrected_increment"] = {
        "before": "current R714",
        "after": "past252 R775",
        "interpretation": "whole corrected candidate against static control, not isolated macro effect",
    }
    params["prepared_matrix_binding"]["score_binding"] = {
        arm: {
            w: {
                field: values[field + ("_past252" if arm == "past252" else "")]
                for field in fields
            }
            for w, values in bindings.items()
        }
        for arm, fields in ARMS.items()
    }
    params["standard_validation"]["parameter_mc"]["reason"] = (
        "Two fixed conditional comparisons without parameter selection"
    )
    prices = service.engine.repo.get_index_daily(
        "000300.SH", axis.START, axis.END, columns=["date", "close"]
    ).sort("date")
    p["input_hashes"].update(
        price_index_sha256=json_digest([(str(d), v) for d, v in prices.iter_rows()]),
        official_index_sha256=official.load_snapshot()["sha256"],
        official_manifest_sha256=official._verify_sidecar(official.SNAPSHOT_MANIFEST),
        unrun_disposition_sha256=base.r710.runtime.verify_sidecar(
            PREREG.parent / "r804_unrun_disposition_amendment.json"
        ),
    )
    for mod in [replay, base, official, p5, base.r708, base.r710]:
        path = Path(mod.__file__)
        p["input_hashes"][path.stem] = design._sha256(path)
    return ResearchPreregistration.model_validate(p).model_dump(mode="json")


def require_push():
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT)

    head = git("rev-parse", "HEAD").strip()
    if git("ls-remote", "origin", "refs/heads/main").split()[:1] != [head]:
        raise ValueError("main not verified")
    for path in (
        PREREG,
        Path(str(PREREG) + ".sha256"),
        ROOT / RUNNER,
        Path(replay.__file__),
    ):
        if git("show", "HEAD:" + str(path.relative_to(ROOT))) != path.read_bytes():
            raise ValueError("uncommitted binding")
    if list(PREREG.parent.glob("r804c_conditional_impact_result.*")):
        raise FileExistsError("R804C already published")
    return head.decode()


def measure(prepared, frozen, price, total):
    from app.backtest import engine

    _, _, _, service, configs, matrices, rows = prepared
    from tivelo_backtest.legacy import simulator

    legacy, legacy_sha = replay.load_pinned_legacy_simulator()
    if (
        legacy_sha != frozen["input_hashes"]["legacy_simulator_sha256"]
        or engine.LegacySimulator is not simulator.LegacySimulator
        or design._sha256(Path(simulator.__file__))
        != frozen["input_hashes"]["current_simulator_sha256"]
    ):
        raise ValueError("matcher binding drift")
    current = engine.LegacySimulator
    runs = []
    paths = {}
    for arm, row in grid(rows):
        field, w, cost = row["variant"], row["window"], row["cost"]
        source = row["old_replay_binding"]
        label = f"R804C/{arm}/{field}/{w}/{cost}"
        cls = legacy.LegacySimulator if arm == "legacy" else current
        with replay.use_simulator_class(cls):
            if type(service.engine._execution()) is not cls:
                raise ValueError("unexpected simulator")
            run = replay.run_with_evidence_replay(
                service,
                configs[field, w, cost],
                matrices[w, "_past252" if arm == "past252" else ""],
                source_row=source,
                variant=field,
                matcher_version=arm,
                label=label,
                data_dir=ROOT / "data",
                source_manifest_path=source_path(row),
                require_exact_match=arm == "legacy",
                expected_profile=source["profile"],
                profile_fn=lambda curve, trades: base.r708.aligned_profile(
                    {"curve": curve, "trades": trades}, price
                ),
            )
        manifest = json.loads((ROOT / "data" / run["manifest_path"]).read_bytes())
        if (
            manifest["config_sha256"] != source["config_sha256"]
            or manifest["runtime"]["code_sha256"]
            != frozen["parameters"]["runtime_code_binding"]["code_sha256"]
        ):
            raise ValueError("manifest drift " + label)
        run.update(
            window=w,
            cost=cost,
            phase=row["phase"],
            source_run_id=source["run_id"],
            matcher_sha256=frozen["input_hashes"][
                "legacy_simulator_sha256"
                if arm == "legacy"
                else "current_simulator_sha256"
            ],
            final_state=run["curve"][-1],
            official_profile=official._profile(run, total),
            pending_exit_positions=run["stats"].get("pending_exit_positions"),
        )
        paths[run["run_id"]] = {k: run.pop(k) for k in ("curve", "trades")}
        run.pop("stats")
        runs.append(run)
        print(len(runs), label, run["run_id"], flush=True)
    if len(paths) != 60:
        raise ValueError("duplicate execution")
    return runs, paths


def comparisons(runs):
    index = {
        (r["matcher_version"], r["variant"], r["window"], r["cost"]): r for r in runs
    }
    deltas = []
    for r in runs:
        arm, field, w, c = r["matcher_version"], r["variant"], r["window"], r["cost"]
        if arm == "legacy":
            continue
        pairs = (
            [("terminal", "legacy", field)]
            if arm == "current"
            else [
                ("macro", "current", field),
                ("corrected_increment", "current", axis.CONTROL),
            ]
        )
        for name, old, ref in pairs:
            before = index[old, ref, w, c]
            deltas.append(
                dict(
                    axis=name,
                    variant=field,
                    window=w,
                    cost=c,
                    before=before["run_id"],
                    after=r["run_id"],
                    delta=base._profile_delta(before["profile"], r["profile"]),
                    trades_changed=r["trades_sha256"] != before["trades_sha256"],
                    curve_changed=r["curve_sha256"] != before["curve_sha256"],
                )
            )
    return deltas


def publish(frozen, digest, head, runs, paths):
    import gzip

    params = frozen["parameters"]
    metrics = dict(
        runs=runs,
        comparisons=comparisons(runs),
        verified_revision=head,
        standard_validation={
            **params["standard_validation"],
            "schema_version": 1,
            "artifacts": [],
        },
    )
    limits = frozen["gates"]["known_limits"]
    result = base.r708.engine.ResearchResultEnvelope(
        research_id="R804C",
        research_type=RESEARCH_TYPE,
        runner=RUNNER,
        runner_sha256=frozen["runner_sha256"],
        preregistration_sha256=digest,
        generated_at=datetime.now(timezone.utc),
        conclusion="diagnostic_only",
        metrics=metrics,
        gate_results=dict(exact_old_replays=24, corrected_runs=36, active_version=None),
        source_result_hashes=list(params["source_results"].values()),
        known_limits=limits,
        negative_knowledge=[
            "全训练阈值会使用早期信号日之后的观测。校准修正不能消除配对选择或固定成员偏差。"
        ],
        output_policy=base.r710.runtime.output_policy(),
    )
    md = [
        "# R804C 固定池撮合与宏观校准影响",
        "",
        *limits,
        "",
        "旧端强制期末平仓。修复后未平仓只估值，盈亏比与利润因子仅含闭合交易。详细现金、估值来源、待退出意图见结果 JSON，曲线与交易按 run_id 收录。",
        "",
        "|版本|组合|窗口|成本|年化|价格超额|全收益超额|最大回撤|闭合交易|",
        "|---|---|---|---|---:|---:|---:|---:|---:|",
    ]
    for r in runs:
        a = r["profile"]
        md.append(
            f"|{r['matcher_version']}|{r['variant']}|{r['window']}|{r['cost']}|{a['annualized_return']:.3%}|{a['annualized_excess']:.3%}|{r['official_profile']['annualized_excess']:.3%}|{a['max_drawdown']:.3%}|{a['trade_count']}|"
        )
    raw = json.dumps(
        paths,
        sort_keys=True,
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
    ).encode()
    return base.r708.engine.publish_research_artifacts(
        ROOT / "data",
        preregistration_path=PREREG,
        result=result,
        markdown="\n".join(md) + "\n",
        operation="r804c_conditional_impact_published",
        attachments=[
            ("r804c_conditional_impact_paths.json.gz", gzip.compress(raw, mtime=0))
        ],
    )


def main():
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    for option in ["--design-check", "--freeze", "--preflight", "--run"]:
        group.add_argument(option, action="store_true")
    args = parser.parse_args()
    prepared = prepare()
    expected = payload(prepared)
    raw = (
        json.dumps(
            expected, sort_keys=True, ensure_ascii=False, indent=2, allow_nan=False
        )
        + "\n"
    ).encode()
    if args.design_check:
        print("R804C design", len(expected["parameters"]["run_plan"]), len(raw))
        return
    if args.freeze:
        base.r710.source.engine._write_immutable(PREREG, raw)
    digest = design._verify_frozen(PREREG, expected)
    print("verified", digest, flush=True)
    if args.run:
        head = require_push()
        frozen = json.loads(PREREG.read_bytes())
        price = base.r710.runtime.base._r644()._r554()._load_hs300_returns(prepared[3])
        total = official.official_returns(
            price, official.load_snapshot()["close_by_date"], axis.START.isoformat()
        )
        runs, paths = measure(prepared, frozen, price, total)
        print(publish(frozen, digest, head, runs, paths))


if __name__ == "__main__":
    main()
