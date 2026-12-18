"""R802 historical membership sensitivity against R804C's corrected fixed paths."""

from __future__ import annotations

import argparse
import gzip
import json
import subprocess
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

import numpy as np
import preflight_r802_member_scores as scores
import r802_dynamic_inputs as dyn
import research_r804c_conditional_impact as c

from app.backtest.evidence import json_digest
from app.backtest.matrix import build_basic_filter_mask
from app.factor_research.research_contract import ResearchPreregistration

ROOT = c.ROOT
RUNNER = "scripts/research_r802_dynamic_membership.py"
RESEARCH_TYPE = "diagnostic_simulation"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r802_dynamic_membership_preregistration.json"
)
PREREG = ROOT / RESEARCH_PREREGISTRATION
FIXED = c.PREREG.with_name("r804c_conditional_impact_result.json")
PATHS = c.PREREG.with_name("r804c_conditional_impact_paths.json.gz")
FIELDS = (c.axis.CONTROL, c.axis.CANDIDATE)
SHA = c.design._sha256
VERIFY = c.base.r710.runtime.verify_sidecar


def grid(rows):
    keep = {FIELDS[0]: "current", FIELDS[1]: "past252"}
    selected = [r for r in rows if r["matcher_version"] == keep[r["variant"]]]
    costs = {
        "2x": "f1 f2 f3 train validation recent full",
        "3x": "train validation recent full",
        "5x": "full",
    }
    expected = {
        (field, w, k) for field in FIELDS for k, windows in costs.items() for w in windows.split()
    }
    if (
        {(r["variant"], r["window"], r["cost"]) for r in selected} != expected
        or len({r["run_id"] for r in selected}) != len(selected)
        or len(selected) != 24
    ):
        raise ValueError("incomplete or duplicate corrected grid")
    return selected


@contextmanager
def member_strategy(strategy, market, membership, mask):
    # The local StrategyDef instance is shared by the batch and evidence prefix calls.
    impl = strategy.matrix_strategy
    original = impl.compute_signals

    def compute(data, params):
        n = len(data.timestamp_labels)
        if tuple(data.symbols) != tuple(market.symbols) or tuple(data.timestamp_labels) != tuple(
            market.timestamp_labels[:n]
        ):
            raise ValueError("unexpected member signal axes")
        return dyn.apply_membership_to_signals(
            original(data, params), data.timestamp_labels, data.symbols, membership, mask=mask[:n]
        )

    with patch.object(impl, "compute_signals", new=compute):
        yield


def check_market(service, cfg, original, market, mask):
    cols = [market.symbols.index(y) for y in original.symbols]
    if tuple(original.timestamp_labels) != tuple(market.timestamp_labels):
        raise ValueError("calendar drift")
    strategy = service.strategy_engine.get(cfg.strategy_id)
    basic = service._effective_basic_filter(strategy, cfg.overrides)
    if not np.array_equal(
        build_basic_filter_mask(original, basic), build_basic_filter_mask(market, basic)[:, cols]
    ):
        raise ValueError("original basic filter drift")
    fields = (
        "open",
        "high",
        "low",
        "close",
        "volume",
        "tradable",
        "limit_up_locked",
        "limit_down_locked",
    )
    for key in (*fields, "amount", "raw_close", "raw_high", "raw_low", "turnover_rate"):

        def values(m, key=key):
            return getattr(m, key) if key in fields else m.fields[key]

        a, b = values(original), values(market)[:, cols]
        if key == "volume":
            a = np.where(np.isfinite(original.close), a, np.nan)
        if not np.array_equal(a, b, equal_nan=True):
            raise ValueError("original market drift " + key)
    return {
        key: c.axis.array_digest(value)
        for key, value in {
            **{k: getattr(market, k) for k in fields},
            **market.fields,
            "membership": mask,
        }.items()
    } | {"names": json_digest(list(market.names)), "basic_filter": json_digest(basic)}


def check_signals(service, cfg, m, inputs, mask, runtime):
    strategy = service.strategy_engine.get(cfg.strategy_id)
    removed = mask[:-1] & ~mask[1:]
    details = {}
    with member_strategy(strategy, m, inputs.membership, mask):
        for field in FIELDS:
            if np.isfinite(m.fields[field][~mask]).any():
                raise ValueError("nonmember score")
            signals = c.axis.signal_matrix(
                m, field, cfg.params, runtime, strategy=strategy, overrides=cfg.overrides
            )
            code = signals.exit_signal_ids.index(dyn.MEMBER_REMOVED_SIGNAL)
            if (
                signals.entry[~mask | ~np.isfinite(m.close)].any()
                or not np.all(signals.exit[1:][removed])
                or not np.all(signals.exit_signal_code[1:][removed] == code)
            ):
                raise ValueError("membership signal drift")
            details[field] = dict(
                entries=int(signals.entry.sum()),
                removals=int(removed.sum()),
                without_quote=int((removed & ~np.isfinite(m.close[1:])).sum()),
                entry=c.axis.array_digest(signals.entry),
                exit=c.axis.array_digest(signals.exit),
                score=c.axis.array_digest(signals.score),
            )
    return details


def prepare():
    seed = c.prepare()
    source = c.payload(seed)
    prereg = c.design._verify_frozen(c.PREREG, source)
    result_sha, path_sha = VERIFY(FIXED), VERIFY(PATHS)
    result = json.loads(FIXED.read_bytes())
    if result["preregistration_sha256"] != prereg:
        raise ValueError("source identity drift")
    rows = grid(result["metrics"]["runs"])
    inputs = dyn.build_inputs(ROOT)
    service = seed[3]
    runtime = c.axis._runtime(ROOT)
    plan = []
    matrices, masks, bindings, signals, configs = {}, {}, {}, {}, {}
    for row in rows:
        field, w, cost = row["variant"], row["window"], row["cost"]
        c.replay.verify_frozen_manifest(
            ROOT / "data" / row["manifest_path"], row["manifest_sha256"]
        )
        old = seed[4][field, w, cost]
        if w not in matrices:
            ref = seed[5][w, ""]
            cfg, item = dyn.prepare_dynamic(service, old, inputs, calendar=ref)
            m = item.market_data
            mask = dyn.membership_mask(m.timestamp_labels, m.symbols, inputs.membership)
            if len(m.symbols) != 422 or not np.all(
                mask[item.start_id : item.stop_id].sum(axis=1) == 300
            ):
                raise ValueError("membership drift")
            bindings[w] = check_market(service, cfg, ref.market_data, m, mask)
            signals[w] = check_signals(service, cfg, m, inputs, mask, runtime)
            matrices[w], masks[w] = item, mask
        cfg = replace(old, symbols=list(matrices[w].market_data.symbols))
        if service._matrix_prepare_signature(cfg) != matrices[w].signature:
            raise ValueError("prepared signature drift")
        effective = service._config_to_dict(cfg)
        effective["params"] = service._normalize_params(
            cfg.params, service.strategy_engine.get(cfg.strategy_id)
        )
        configs[row["run_id"]] = cfg
        plan.append(
            dict(
                variant=field,
                window=w,
                cost=cost,
                reuse_fixed=row["run_id"],
                manifest_sha256=row["manifest_sha256"],
                dynamic_config_sha256=json_digest(effective),
            )
        )
    if masks["full"].sum() != 327900:
        raise ValueError("incomplete member days")
    metadata = json.loads(json.dumps(inputs.source_info, default=str, allow_nan=False))
    metadata["pricing"] = scores.pricing_eligibility(
        inputs.membership, inputs.prices, inputs.scores
    )
    metadata["missing_industry"] = sorted(set(cfg.symbols) - set(cfg.params["industry_by_symbol"]))
    params = source["parameters"]
    runtime_binding = params["runtime_code_binding"]
    runtime_binding.pop("legacy_revision")
    runtime_binding["actual_matcher_sha256"] = {
        "dynamic": source["input_hashes"]["current_simulator_sha256"]
    }
    params["standard_validation"]["parameter_mc"]["reason"] = (
        "No search; two fixed definitions under two membership conventions"
    )
    source["parameters"] = {
        k: params[k]
        for k in [
            "cutoff",
            "windows",
            "fixed_symbols",
            "portfolio_binding_required",
            "historical_pit_claim",
            "survivorship_bias",
            "standard_validation",
            "runtime_code_binding",
        ]
    }
    source["parameters"].update(
        run_plan=plan,
        planned_execution_count=24,
        reused_count=24,
        run_status="requires_verified_push",
        source_results={"R804C": result_sha},
        source_preregistrations={"R804C": prereg},
        member_inputs=metadata,
        matrix_fields=bindings,
        signals=signals,
        prepared_matrix_binding=dict(
            measured_before_any_return_run=True,
            windows={w: c.base.r630._prepared_preview(p) for w, p in matrices.items()},
            score_binding={w: {f: b[f] for f in FIELDS} for w, b in bindings.items()},
        ),
        comparison="Dynamic minus fixed per variant, corrected R775 minus R714 per pool, then dynamic minus fixed increment. All windows and costs. No selection.",
        configuration_rule="R804C current R714 and past252 R775 only. Same calendar, matching, weights, null skip and costs. R381 close membership before cross-sectional scoring. Exit on removal at next executable open, pending through gaps.",
    )
    source["input_hashes"].update(
        r804c_result=result_sha,
        r804c_paths=path_sha,
        r804c_prereg=prereg,
        r804c_runner=SHA(Path(c.__file__)),
        member_scores=SHA(Path(scores.__file__)),
        dynamic_inputs=SHA(Path(dyn.__file__)),
        member_inputs=json_digest(metadata),
    )
    source["sample"].update(
        historical_symbols=422, daily_members=300, membership="R381 reconstruction_proxy"
    )
    source.update(
        research_id="R802",
        runner=RUNNER,
        runner_sha256=SHA(ROOT / RUNNER),
        created_at=datetime.now(UTC).isoformat(timespec="seconds"),
        question="历史成员重算后，两种组合的收益风险及相对增量如何变化？",
        hypothesis="固定池可能高估收益。成员、补价、筛选可用性、截面与持仓移出一起变化，增强增量未必保持。",
        gates=dict(
            active_version=None,
            planned_execution_count=24,
            reused_count=24,
            known_limits=[
                "已知 R775、R800、R801/A 和 R804C 结果。宏观配对用过验证期，财务修订、成员、行业、证券名称和宏观均非严格 PIT，不作独立验证。",
                "R797 补价实际为腾讯 hfq 按末端原价重锚，原清单 qfq 标签不准确。缺价不回填。证券状态和涨跌停依赖本地快照。",
                "缺完整历史股本。动态池总股本全空，市值下限按共享引擎跳过，原283基础过滤逐格等价。换手缺失不倒填。两只缺行业的股票沿用原策略默认处理。",
                "组合差异包含覆盖和交易路径影响，不能识别单独的幸存者偏差。不选参、不激活、不生成账户目标。",
            ],
        ),
        falsification_checks=[
            "固定池同一版本证据须与 R804C 绑定一致，原283行情与有效过滤不漂移。",
            "非成员不得入场，移出无价也发退出信号，未成交只估值。",
            "披露全部窗口及负结果，不以单窗或收益改善作为验收条件。",
        ],
    )
    frozen = ResearchPreregistration.model_validate(source).model_dump(mode="json")
    return frozen, service, inputs, matrices, masks, configs, rows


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
        Path(dyn.__file__),
        Path(scores.__file__),
        Path(c.__file__),
    ):
        if git("show", "HEAD:" + str(path.relative_to(ROOT))) != path.read_bytes():
            raise ValueError("uncommitted binding")
    if list(PREREG.parent.glob("r802_dynamic_membership_result.*")):
        raise FileExistsError("R802 already published")
    return head.decode()


def path_diagnostics(run, market, mask):
    dates = {str(v): i for i, v in enumerate(market.timestamp_labels)}
    cols = {v: i for i, v in enumerate(market.symbols)}
    gaps = []
    terminal = run["terminal_details"]["terminal_valuations"]
    if terminal is None:
        raise ValueError("missing terminal details")
    for t in [*run["trades"], *terminal]:
        col = cols[t["symbol"]]
        signal = dates[t["entry_signal_date"]]
        start = dates[t["entry_date"]]
        if not mask[signal, col] or start <= signal:
            raise ValueError("invalid entry signal timing or membership")
        end = dates[t["exit_date"]] if "exit_date" in t else dates[t["valuation_date"]] + 1
        for i in np.flatnonzero(~np.isfinite(market.close[start:end, col])) + start:
            gaps.append(
                dict(
                    symbol=t["symbol"],
                    date=str(market.timestamp_labels[i]),
                    member=bool(mask[i, col]),
                )
            )
    return dict(
        held_missing_close=gaps,
        removal_exits=sum(
            t.get("exit_signal_id") == dyn.MEMBER_REMOVED_SIGNAL for t in run["trades"]
        ),
        blocked_exits=sum((t.get("blocked_exit_days") or 0) > 0 for t in run["trades"]),
        open_pending_removal=sum(
            t.get("pending_exit_signal_id") == dyn.MEMBER_REMOVED_SIGNAL for t in terminal
        ),
    )


def measure(prepared, frozen, price, total):
    from tivelo_backtest.legacy import simulator

    _, service, inputs, matrices, masks, configs, rows = prepared
    matcher = SHA(Path(simulator.__file__))
    if (
        matcher != frozen["input_hashes"]["current_simulator_sha256"]
        or type(service.engine._execution()) is not simulator.LegacySimulator
    ):
        raise ValueError("matcher drift")
    runs, paths = [], {}
    for row, plan in zip(rows, frozen["parameters"]["run_plan"], strict=True):
        field, w, cost = row["variant"], row["window"], row["cost"]
        cfg = configs[row["run_id"]]
        market = matrices[w].market_data
        label = f"R802/dynamic/{field}/{w}/{cost}"
        with member_strategy(
            service.strategy_engine.get(cfg.strategy_id), market, inputs.membership, masks[w]
        ):
            run = c.replay.run_with_evidence_replay(
                service,
                cfg,
                matrices[w],
                source_row=row,
                variant=field,
                matcher_version="dynamic",
                label=label,
                data_dir=ROOT / "data",
                source_manifest_path=ROOT / "data" / row["manifest_path"],
                require_exact_match=False,
                profile_fn=lambda curve, trades: c.base.r708.aligned_profile(
                    {"curve": curve, "trades": trades}, price
                ),
            )
        manifest = json.loads((ROOT / "data" / run["manifest_path"]).read_bytes())
        if (
            manifest["config_sha256"] != plan["dynamic_config_sha256"]
            or manifest["runtime"]["code_sha256"]
            != frozen["parameters"]["runtime_code_binding"]["code_sha256"]
        ):
            raise ValueError("manifest drift " + label)
        run.update(
            window=w,
            cost=cost,
            phase=row["phase"],
            source_run_id=row["run_id"],
            matcher_sha256=matcher,
            final_state=run["curve"][-1],
            official_profile=c.official._profile(run, total),
            pending_exit_positions=run["stats"].get("pending_exit_positions"),
            membership_diagnostics=path_diagnostics(run, market, masks[w]),
        )
        paths[run["run_id"]] = {k: run.pop(k) for k in ("curve", "trades")}
        run.pop("stats")
        runs.append(run)
        print(len(runs), label, run["run_id"], flush=True)
    if len(paths) != 24:
        raise ValueError("duplicate execution")
    return runs, paths


def comparisons(rows, runs):
    def index(data):
        return {(r["window"], r["cost"], r["variant"]): r for r in data}

    fixed, dynamic = index(rows), index(runs)
    if fixed.keys() != dynamic.keys() or len(dynamic) != len(rows) or len(runs) != len(rows):
        raise ValueError("incomplete paired results")
    delta = c.base._profile_delta
    result = []
    for w, k in sorted({(w, k) for w, k, _ in fixed}):
        a, b, x, y = [pool[w, k, field] for pool in (fixed, dynamic) for field in FIELDS]
        control, candidate, dyn_control, dyn_candidate = [r["profile"] for r in (a, b, x, y)]
        old, new = delta(control, candidate), delta(dyn_control, dyn_candidate)
        result.append(
            dict(
                window=w,
                cost=k,
                fixed_ids=[a["run_id"], b["run_id"]],
                dynamic_ids=[x["run_id"], y["run_id"]],
                control_change=delta(control, dyn_control),
                candidate_change=delta(candidate, dyn_candidate),
                fixed_increment=old,
                dynamic_increment=new,
                increment_change=delta(old, new),
            )
        )
    return result


def publish(frozen, digest, head, runs, paths):
    rows = grid(json.loads(FIXED.read_bytes())["metrics"]["runs"])

    params = frozen["parameters"]
    metrics = dict(
        runs=runs,
        comparisons=comparisons(rows, runs),
        verified_revision=head,
        standard_validation={
            **params["standard_validation"],
            "schema_version": 1,
            "artifacts": [],
        },
    )
    limits = frozen["gates"]["known_limits"]
    result = c.base.r708.engine.ResearchResultEnvelope(
        research_id="R802",
        research_type=RESEARCH_TYPE,
        runner=RUNNER,
        runner_sha256=frozen["runner_sha256"],
        preregistration_sha256=digest,
        generated_at=datetime.now(UTC),
        conclusion="diagnostic_only",
        metrics=metrics,
        gate_results=dict(fixed_reused=24, dynamic_runs=24, active_version=None),
        source_result_hashes=list(params["source_results"].values()),
        known_limits=limits,
        negative_knowledge=[
            "每日成员内重算无法隔离补价、状态及移出持仓的影响，不能把差额直接用于校正其他组合。"
        ],
        output_policy=c.base.r710.runtime.output_policy(),
    )
    md = [
        "# R802 历史成员与固定池敏感性",
        "",
        *limits,
        "",
        "current 为固定 R714，past252 为固定修正 R775，dynamic 为对应的历史成员重算。固定曲线及成交见 R804C。未平仓只估值，盈亏比与利润因子仅含闭合交易。详细现金、估值来源、待退出意图见结果 JSON，曲线与交易按 run_id 收录。",
        "",
        "|版本|组合|窗口|成本|年化|价格超额|全收益超额|最大回撤|闭合交易|",
        "|---|---|---|---|---:|---:|---:|---:|---:|",
    ]
    for r in [*rows, *runs]:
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
    return c.base.r708.engine.publish_research_artifacts(
        ROOT / "data",
        preregistration_path=PREREG,
        result=result,
        markdown="\n".join(md) + "\n",
        operation="r802_dynamic_membership_published",
        attachments=[("r802_dynamic_membership_paths.json.gz", gzip.compress(raw, mtime=0))],
    )


def main():
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    for option in ["--design-check", "--freeze", "--preflight", "--run"]:
        group.add_argument(option, action="store_true")
    args = parser.parse_args()
    prepared = prepare()
    expected = prepared[0]
    raw = (
        json.dumps(expected, sort_keys=True, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    ).encode()
    if args.design_check:
        print("R802 design", len(expected["parameters"]["run_plan"]), len(raw))
        return
    if args.freeze:
        c.base.r710.source.engine._write_immutable(PREREG, raw)
    digest = c.design._verify_frozen(PREREG, expected)
    print("verified", digest, flush=True)
    if args.run:
        head = require_push()
        frozen = json.loads(PREREG.read_bytes())
        price = c.base.r710.runtime.base._r644()._r554()._load_hs300_returns(prepared[1])
        total = c.official.official_returns(
            price, c.official.load_snapshot()["close_by_date"], c.axis.START.isoformat()
        )
        runs, paths = measure(prepared, frozen, price, total)
        print(publish(frozen, digest, head, runs, paths))


if __name__ == "__main__":
    main()
