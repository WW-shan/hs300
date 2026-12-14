#!/usr/bin/env python3
"""R711 tests the continuity of named top-ten tradable shareholders."""

import importlib.util
import sys
from collections import defaultdict
from datetime import date
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

import polars as pl
import research_r710_opening_retest as retest

ROOT, prior, runtime = retest.ROOT, retest.prior, retest.runtime
RESEARCH_ID = "R711"
RESEARCH_TYPE = "diagnostic_simulation"
PREFIX = "r711_holder_retention"
RUNNER = "scripts/research_r711_holder_retention.py"
PLAN = "docs/research-audits/2026-12-15-r711-holder-retention-plan.md"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r711_holder_retention_preregistration.json"
)
PREREG = ROOT / RESEARCH_PREREGISTRATION
FACTOR_ID = "r711_raw"
CANDIDATE = "static13_cq_holder_retention_high_w0p05"
TITLE = "前十大流通股东身份稳定性"
FORMULA = "相邻完整季度前十大流通股东唯一姓名交集数 / 10。较晚公告后的首个交易日收盘起可用，次日开盘成交。高向 0.05，缺值保留对照分。"
QUESTION = "前十大流通股东身份稳定性能否提高静态组合的成本后收益？"
HYPOTHESIS = (
    "跨季留存可能伴随较低换手和更持久的持有意愿。高向 0.05 提高训练三折平均年化超额和复合收益。"
)
NEGATIVE = "同名不保证实际控制人一致，跨季留存不证明期间持续持有。不得按结果反选方向、阈值或权重。"
LIMITS = [
    retest.source.LIMITS[0],
    "本地名单缺少原始发布时间，公告日期按 reconstruction_proxy 使用。更名、名义持有人和第十名门槛变化会影响留存率。",
    retest.source.LIMITS[2],
    "信号日每行业最多 3 只候选，存量无同类上限。交易差异含现金和后续持仓路径变化，重叠窗口不可加总。",
    retest.source.LIMITS[-1],
]
CUTOFF = date(2026, 11, 5)
POOL_SHA256 = "ba99e6335613fd81607f160c28ece5f496cbc77e076380548417e318e34e84b1"


def _holder_panel(dates, symbols, source):
    fields = ["symbol", "period_end", "announce_date", "holder_rank", "holder_name"]
    quarters = defaultdict(list)
    skipped = 0
    for s, end, ann, rank, name in source.select(fields).iter_rows():
        if not end or (end.month, end.day) not in {(3, 31), (6, 30), (9, 30), (12, 31)}:
            skipped += 1
            continue
        quarters[s, end].append((ann, rank, (name or "").strip()))

    by_stock = defaultdict(dict)
    valid = pairs = 0
    for (s, end), group in quarters.items():
        announcements, ranks, names = map(set, zip(*group, strict=True))
        first = min(announcements - {None}, default=date.max)
        complete = (
            len(group) == len(names) == 10
            and ranks == set(range(1, 11))
            and not names.intersection({"", "-", "--", "无", "N/A", "None", "null"})
            and len(announcements) == 1
            and end < first <= CUTOFF
        )
        valid += int(complete)
        by_stock[s][4 * end.year + end.month // 3] = (first, names if complete else set())

    # A visible incomplete report must supersede earlier reports. A delayed prior
    # report can complete the newest pair, but cannot replace its newer quarter.
    rows = []
    for s in symbols:
        history = by_stock[s]
        events = sorted((ann, q) for q, (ann, _) in history.items())
        values = {}
        for q, (ann, names) in history.items():
            previous, old = history.get(q - 1, (date.max, set()))
            if names and old:
                values[q] = (max(ann, previous), len(names & old) / 10)
        pairs += len(values)
        index = latest = 0
        for day in dates:
            while index < len(events) and events[index][0] < day:
                latest = max(latest, events[index][1])
                index += 1
            floor = 4 * day.year + (
                -1 if day.month <= 4 else 1 if day.month <= 8 else 2 if day.month <= 10 else 3
            )
            if latest >= floor and latest in values and values[latest][0] < day:
                rows.append((day, s, values[latest][1]))
    frame = pl.DataFrame(
        rows, schema={"date": pl.Date, "symbol": pl.String, "raw": pl.Float64}, orient="row"
    )
    return frame.sort("date", "symbol"), {
        "source_rows": source.height,
        "non_quarter_rows": skipped,
        "quarters": len(quarters),
        "incomplete_quarters": len(quarters) - valid,
        "valid_pairs": pairs,
    }


def raw_factor(dates: list[date], symbols: list[str]) -> tuple[pl.DataFrame, dict]:
    pool = sha256(b"".join(s.encode() + b"\0" for s in sorted(symbols))).hexdigest()
    if pool != POOL_SHA256 or not dates or dates != sorted(set(dates)) or dates[-1] > CUTOFF:
        raise ValueError("Expected R708 pool and ordered historical signal dates")
    directory = ROOT / "data/research/r87_sina_holder_full"
    paths = [directory / f"{s}.parquet" for s in sorted(symbols)]
    source = (
        pl.scan_parquet(paths, include_file_paths="file")
        .select("symbol", "period_end", "announce_date", "holder_rank", "holder_name", "file")
        .collect()
    )
    if any(Path(p).stem != s for s, p in source.select("symbol", "file").unique().iter_rows()):
        raise ValueError("R711 holder partition symbol mismatch")
    frame, counts = _holder_panel(dates, symbols, source)
    digest = sha256()
    for path in paths:
        digest.update(path.name.encode() + b"\0" + sha256(path.read_bytes()).digest())
    return frame, {
        **counts,
        "source_files": len(paths),
        "source_sha256": digest.hexdigest(),
        "manifest_sha256": sha256((directory / "manifest.json").read_bytes()).hexdigest(),
        "available": frame.height,
        "stock_days": len(dates) * len(symbols),
        "missing_days": len(dates) - frame["date"].n_unique(),
    }


def _private_round(spec):
    # R708 creates two isolated execution adapters on import. Only this copy is customized.
    location = importlib.util.spec_from_file_location("_" + spec.PREFIX, retest.source.__file__)
    m = importlib.util.module_from_spec(location)
    location.loader.exec_module(m)
    for field in (
        "__doc__",
        "RESEARCH_ID",
        "PREFIX",
        "RUNNER",
        "PLAN",
        "PREREG",
        "RESEARCH_PREREGISTRATION",
        "FACTOR_ID",
        "CANDIDATE",
        "FORMULA",
        "LIMITS",
    ):
        setattr(m, field, getattr(spec, field))
    m.adapter.PREFIX = m.PREFIX
    m.control_engine.RESEARCH_ID = m.RESEARCH_ID
    m.selection_protocol = lambda: dict(
        m.history.selection_protocol(), version=m.PREFIX + "_return_first_v1"
    )
    for module in (m.adapter, m.engine):
        module.RESEARCH_ID = m.RESEARCH_ID
        module.CANDIDATE_VARIANT = m.CANDIDATE
        module.VARIANTS = (m.CONTROL, m.CANDIDATE)
        module.selection_protocol = m.selection_protocol
    m.engine.FACTOR_ID, m.engine.FACTOR_DIRECTION = m.FACTOR_ID, "high"
    m.engine.RAW_RANK_FIELD, m.engine.SCORE_FIELD = "_" + m.PREFIX + "_high_rank", m.CANDIDATE
    m.snapshot_paths = lambda: []
    return m


def _prepare(m, spec):
    from app.data_quality.kline_partitions import non_trading_day_filter

    source = {}

    def signal(quotes):
        frame = quotes.filter(
            non_trading_day_filter() & pl.col("date").is_between(*runtime.OUTER_WINDOWS["full"])
        )
        values, counts = spec.raw_factor(
            frame["date"].unique().sort().to_list(), frame["symbol"].unique().sort().to_list()
        )
        source.update(counts)
        return values.rename({"raw": m.FACTOR_ID})

    m.margin_panel = signal
    loaded = retest.prepare(module=m)
    loaded["score_diagnostics"]["raw_source"] = source
    return loaded


def _bind_controls(params, old, rows):
    control = retest.source.CONTROL
    a, b = (p["prepared_matrix_binding"] for p in (params, old))
    if (
        any(
            params[k] != old[k]
            for k in ("runtime_code_binding", "windows", "control_variant", "control_rule")
        )
        or params["score_diagnostics"]["benchmark_source"]
        != old["score_diagnostics"]["benchmark_source"]
        or a["windows"] != b["windows"]
        or any(
            a["score_binding"][w][control] != b["score_binding"][w][control] for w in a["windows"]
        )
    ):
        raise ValueError("R710 control inputs changed")

    def grid(p):
        return [
            (row, sha)
            for row, sha in zip(p["run_budget"]["runs"], p["execution_config_sha256"], strict=True)
            if row["variant"] == control
        ]

    specs = grid(params)
    records = [row for row in rows if row["variant"] == control]
    if (
        len(specs) != 12
        or specs != grid(old)
        or len(records) != 12
        or any(len({r[k] for r in records}) != 12 for k in ("run_id", "manifest_sha256"))
    ):
        raise ValueError("R710 control grid drift")
    controls = {}
    for (spec, config), row in zip(specs, records, strict=True):
        if (
            any(row[k] != v for k, v in spec.items())
            or prior._manifest(ROOT, row)["config_sha256"] != config
        ):
            raise ValueError("R710 control configuration changed")
        controls[row["window"] + "|" + row["cost"]] = row
    return controls


def _design(m, spec, original, loaded):
    from app.factor_research.research_contract import validate_result_for_preregistration

    pre_sha, raw = prior._read_verified_sidecar(retest.PREREG)
    pre = prior.ResearchPreregistration.model_validate_json(raw)
    digest, raw = prior._read_verified_sidecar(
        retest.PREREG.with_name(retest.PREFIX + "_result.json")
    )
    result = m.engine.ResearchResultEnvelope.model_validate_json(raw)
    if (
        validate_result_for_preregistration(pre, result, preregistration_sha256=pre_sha)
        or pre.research_id != retest.RESEARCH_ID
        or pre.runner != retest.RUNNER
        or pre.runner_sha256 != runtime.sha256(ROOT / retest.RUNNER)
        or result.metrics["design"] != pre.parameters
        or result.gate_results["no_observed_deficits"] is not True
    ):
        raise ValueError("R710 source drift or unresolved opening deficits")
    plan = original(loaded)
    plan.update(question=spec.QUESTION, hypothesis=spec.HYPOTHESIS)
    params, hashes = plan["parameters"], plan["input_hashes"]
    controls = _bind_controls(params, pre.parameters, result.metrics["runs"])
    loaded["r710_controls"] = controls
    keys = ("run_id", "manifest_sha256", "curve_sha256", "trades_sha256")
    params["r710_controls"] = {key: {k: row[k] for k in keys} for key, row in controls.items()}
    params["source_results"][retest.PREFIX] = digest
    hashes[retest.PREFIX + "_preregistration"] = pre_sha
    hashes[retest.PREFIX + "_result"] = digest
    hashes[m.RESEARCH_ID.lower() + "_plan_sha256"] = hashes.pop("r708_plan_sha256")
    hashes.pop("backend/tests/test_research_r708_margin_flow.py")
    for name in {
        RUNNER,
        retest.RUNNER,
        retest.source.RUNNER,
        retest.capacity.RUNNER,
        prior.RUNNER,
        Path(prior.r669.__file__).relative_to(ROOT).as_posix(),
        runtime.SCORE_WEIGHT_IMPLEMENTATION,
        f"backend/tests/test_research_{m.PREFIX}.py",
    }:
        hashes[name] = runtime.sha256(ROOT / name)
    for key, value in params["score_diagnostics"]["raw_source"].items():
        if key.endswith("_sha256"):
            hashes[m.PREFIX + "_" + key] = value
    return prior.ResearchPreregistration.model_validate(plan).model_dump(mode="json")


def _compare(m, controls, runs, metrics):
    before, increments, changes = {}, [], []
    for row, config in zip(
        metrics["runs"], metrics["design"]["execution_config_sha256"], strict=True
    ):
        key = row["window"] + "|" + row["cost"]
        trades = runs[row["variant"] + "|" + key]["trades"]
        row["trades_sha256"] = runtime.canonical_sha256(trades)
        if prior._manifest(ROOT, row)["config_sha256"] != config:
            raise ValueError("execution configuration changed")
        if row["variant"] == m.CONTROL:
            old = controls[key]
            if any(row[k] != old[k] for k in ("profile", "curve_sha256", "trades_sha256")):
                raise ValueError("R710 control replay mismatch: " + key)
            before[key] = row["profile"], trades
        else:
            profile, base = before[key]
            summary, details = retest.trade_changes(row, base, trades)
            changes.extend(details)
            increments.append(
                dict(
                    window=row["window"],
                    cost=row["cost"],
                    profile_delta=retest.profile_delta(profile, row["profile"]),
                    trade_changes=summary,
                )
            )
    name, data = m.PREFIX + "_trade_changes.csv", retest.trade_csv(changes)
    metrics["increments"] = increments
    metrics["trade_changes"] = dict(path=name, sha256=sha256(data).hexdigest(), rows=len(changes))
    return name, data


def _report(spec, markdown, metrics):
    diagnostics = metrics["design"]["score_diagnostics"]
    raw = diagnostics["raw_source"]
    name = metrics["trade_changes"]["path"]
    lines = [
        markdown.replace(
            "# R708 月末单日融资买入占比", f"# {spec.RESEARCH_ID} {spec.TITLE}"
        ).replace("加融资流量", "加" + spec.TITLE),
        f"固定网格可算 {raw['available']}/{raw['stock_days']}，交易行排名覆盖 {diagnostics['candidate_coverage_full']:.2%}。",
        "训练期逐日秩相关均值 "
        + "，".join(
            f"{k} {v['mean']}" for k, v in metrics["train_daily_rank_correlations"].items()
        ),
        "",
        "## 候选相对静态对照的成本后变化",
        "",
        f"12 条对照已核对 R710 净值、交易和风险画像。[逐笔交易差异]({name}) 按股票和建仓日匹配，old 对照，new 候选。5x 仅作压力披露。",
        "",
        "|窗口|成本|年化超额差|回撤差|新增|剔除|共同交易变化数|新增损益|剔除原损益|共同损益差|净损益差|",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for inc in metrics["increments"]:
        delta, summary = inc["profile_delta"], inc["trade_changes"]
        cells = [inc["window"], inc["cost"]]
        cells += [
            format(delta[k], "+.2%") if delta[k] is not None else "unknown"
            for k in ("annualized_excess", "max_drawdown")
        ]
        cells += [str(summary[k]) for k in ("added", "removed", "changed")]
        cells += [
            format(summary[k], "+.2f")
            for k in ("added_pnl", "removed_pnl", "common_pnl_delta", "net_pnl_delta")
        ]
        lines.append("|" + "|".join(cells) + "|")
    return "\n".join(lines) + "\n"


def _study(m, spec, original, loaded, plan, digest):
    analysis, publish = m.adapter._analysis, m.engine.publish_research_artifacts
    completed = {}

    def capture(runs, selection):
        completed.update(runs)
        return analysis(runs, selection)

    def attach(root, *, result, markdown, attachments, **kwargs):
        payload = result.model_dump()
        metrics = payload["metrics"]
        csv = _compare(m, loaded["r710_controls"], completed, metrics)
        payload["negative_knowledge"] = [spec.NEGATIVE]
        return publish(
            root,
            result=m.engine.ResearchResultEnvelope.model_validate(payload),
            markdown=_report(spec, markdown, metrics),
            attachments=[*attachments, csv],
            **kwargs,
        )

    with (
        patch.object(m.adapter, "_analysis", capture),
        patch.object(m.engine, "publish_research_artifacts", attach),
    ):
        return original(loaded, plan, digest)


def run_round(spec, argv=None):
    m = _private_round(spec)
    design, study = m.design, m.study
    m.prepare = lambda: _prepare(m, spec)
    m.design = lambda loaded: _design(m, spec, design, loaded)
    m.study = lambda loaded, plan, digest: _study(m, spec, study, loaded, plan, digest)
    return m.main(argv)


def main(argv=None):
    return run_round(sys.modules[__name__], argv)


if __name__ == "__main__":
    main()
