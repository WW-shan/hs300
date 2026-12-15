#!/usr/bin/env python3
"""R735 tests D6 stability and concentration joint change."""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from collections import defaultdict
from pathlib import Path
from datetime import datetime
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT / "scripts", ROOT / "backend"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import research_r714_financial_correction_replay as baseline  # noqa: E402
import research_r715_core_factor_ablation as r715  # noqa: E402

RESEARCH_ID = "R735"
RESEARCH_TYPE = "diagnostic_simulation"
PREFIX = "r735_holder_stability_concentration"
RUNNER = "scripts/research_r735_holder_stability_concentration.py"
PLAN = "docs/research-audits/2026-12-16-r735-holder-stability-concentration-plan.md"
RESEARCH_PREREGISTRATION = "data/factor_research/research/r735_holder_stability_concentration_preregistration.json"
PREREG = ROOT / RESEARCH_PREREGISTRATION
FACTOR_ID = "d6_holder_stability_concentration"
CANDIDATE = "static13_cq_holder_stability_concentration_high_w0p05"
RAW_RANK_FIELD = "_r735_d6_high_rank"
FORMULA = "相邻完整季度前十名流通股东身份留存率与前十名持股集中度上升的联合信号，较晚公告后首个交易日可见，高向 0.05。"
LIMITS = [
    "固定 R630 的 283 只股票；股东名单为 R87 历史代理，公告日期为重建时点。",
    "只配对相邻完整季度，缺名单、季度断档或公告不完整时为空；不跨缺季沿用。",
    "D6 联合观察身份留存与集中度变化，区分稳定持有与持续吸筹，不单独使用 D1–D5 的单一方向。",
    "只测试高向 0.05，不扩展方向、权重、状态或参数网格。",
]


def _base_module():
    path = ROOT / "scripts/research_r717_industry_profit_breadth.py"
    spec = importlib.util.spec_from_file_location("_r735_r717_base", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("R735 cannot load R717 base")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    module.RESEARCH_ID = "R735"
    module.PREFIX = "r735_holder_stability_concentration"
    module.RUNNER = "scripts/research_r735_holder_stability_concentration.py"
    module.PLAN = "docs/research-audits/2026-12-16-r735-holder-stability-concentration-plan.md"
    module.RESEARCH_PREREGISTRATION = "data/factor_research/research/r735_holder_stability_concentration_preregistration.json"
    module.PREREG = ROOT / module.RESEARCH_PREREGISTRATION
    module.FACTOR_ID = "d6_holder_stability_concentration"
    module.CANDIDATE = "static13_cq_holder_stability_concentration_high_w0p05"
    module.FORMULA = "相邻完整季度前十名流通股东身份留存率与前十名持股集中度上升的联合信号，较晚公告后首个交易日可见，高向 0.05。"
    module.RAW_RANK_FIELD = "_r735_d6_high_rank"
    module.LIMITS = [
        "固定 R630 的 283 只股票；股东名单为 R87 历史代理，公告日期为重建时点。",
        "只配对相邻完整季度，缺名单、季度断档或公告不完整时为空；不跨缺季沿用。",
        "D6 联合观察身份留存与集中度变化，区分稳定持有与持续吸筹，不单独使用 D1–D5 的单一方向。",
        "只测试高向 0.05，不扩展方向、权重、状态或参数网格。",
    ]
    return module


def stability_concentration_panel(symbols: list[str]) -> tuple[pl.DataFrame, dict[str, Any]]:
    directory = ROOT / "data/research/r87_sina_holder_full"
    paths = [directory / f"{symbol}.parquet" for symbol in sorted(symbols)]
    source = pl.scan_parquet(paths).select("symbol", "period_end", "announce_date", "holder_rank", "holder_name", "hold_shares").collect()
    by_quarter = defaultdict(dict)
    for symbol, end, announce, rank, name, shares in source.iter_rows():
        if not end or (end.month, end.day) not in {(3, 31), (6, 30), (9, 30), (12, 31)}:
            continue
        by_quarter[(symbol, end)][rank] = (announce, (name or "").strip(), shares)
    rows = []
    for (symbol, end), holders in by_quarter.items():
        if set(holders) != set(range(1, 11)):
            continue
        if any(announce is None or name in {"", "-", "--", "无", "N/A", "None", "null"} or shares is None or shares <= 0 for announce, name, shares in holders.values()):
            continue
        visible = max(announce for announce, _, _ in holders.values())
        previous = by_quarter.get((symbol, _previous_quarter(end)))
        if not previous or set(previous) != set(range(1, 11)):
            continue
        names = {name for _, name, _ in holders.values() if name not in {"", "-", "--", "无", "N/A", "None", "null"}}
        old_names = {name for _, name, _ in previous.values() if name not in {"", "-", "--", "无", "N/A", "None", "null"}}
        if not names or not old_names:
            continue
        retention = len(names & old_names) / 10.0
        total = sum(shares for _, _, shares in holders.values())
        old_total = sum(shares for _, _, shares in previous.values())
        if total <= 0 or old_total <= 0:
            continue
        concentration = sum((shares / total) ** 2 for _, _, shares in holders.values())
        old_concentration = sum((shares / old_total) ** 2 for _, _, shares in previous.values())
        joint = retention * (concentration - old_concentration)
        rows.append((symbol, end, visible, joint))
    frame = pl.DataFrame(rows, schema={"symbol": pl.String, "period_end": pl.Date, "visible": pl.Date, "joint": pl.Float64}, orient="row")
    frame = frame.with_columns((pl.col("period_end").dt.year() * 4 + pl.col("period_end").dt.quarter()).alias("_period")).sort(["symbol", "_period"]).with_columns(
        pl.col("_period").shift(1).over("symbol").alias("_prev_period")
    ).filter(pl.col("_period") - pl.col("_prev_period") == 1).with_columns(
        (pl.col("visible") + pl.duration(days=1)).alias("_effective")
    )
    return frame.select("symbol", "_period", "_effective", "joint").rename({"joint": "d6_holder_stability_concentration"}).sort(["symbol", "_effective"]), {
        "source_rows": source.height,
        "quarters": len(by_quarter),
        "paired_quarters": frame.height,
    }

def _previous_quarter(value):
    year, month = value.year, value.month
    if month == 3:
        return __import__("datetime").date(year - 1, 12, 31)
    if month == 6:
        return __import__("datetime").date(year, 3, 31)
    if month == 9:
        return __import__("datetime").date(year, 6, 30)
    return __import__("datetime").date(year, 9, 30)


def build_scores() -> tuple[dict[str, Any], dict[str, Any]]:
    panel, base_scores, diagnostics = r715._base_frame()
    start, end = baseline.r710.runtime.OUTER_WINDOWS["full"]
    grid = panel.filter(pl.col("date").is_between(start, end)).select("date", "symbol").sort(["symbol", "date"])
    symbols = sorted(grid["symbol"].unique().to_list())
    holder, holder_diag = stability_concentration_panel(symbols)
    grid = grid.join_asof(
        holder.sort(["symbol", "_effective"]), left_on="date", right_on="_effective", by="symbol", strategy="backward"
    )
    panel = panel.join(base_scores.select("date", "symbol", "static13_cq"), on=["date", "symbol"], how="left", validate="1:1").join(
        grid.select("date", "symbol", "d6_holder_stability_concentration"), on=["date", "symbol"], how="left", validate="1:1"
    )
    columns = r715._core_columns()
    numerator, denominator, _ = r715._core_score(columns)
    cash_valid = pl.col("_r657_rank_cash_quality_residual").is_not_null()
    base_num = numerator + pl.when(cash_valid).then(0.25 * pl.col("_r657_rank_cash_quality_residual")).otherwise(0.0)
    base_den = denominator + pl.when(cash_valid).then(0.25).otherwise(0.0)
    check = panel.with_columns(base_num.alias("_r730_base_num"), base_den.alias("_r730_base_den"), (base_num / base_den * 100.0).alias("_r730_base_check"))
    max_diff = float(check.select((pl.col("_r730_base_check") - pl.col("static13_cq")).abs().max()).item() or 0.0)
    if max_diff > 1e-10:
        raise RuntimeError(f"R730 baseline reconstruction mismatch: {max_diff}")
    scored = check.with_columns(r715.r652._directional_percentile_expr("d6_holder_stability_concentration", "high").alias("_r735_d6_high_rank")).with_columns(
        r715.r664._composite_score_expr(
            numerator=pl.col("_r730_base_num"), denominator=pl.col("_r730_base_den"),
            candidate_rank=pl.col("_r735_d6_high_rank"), candidate_weight=0.05,
        ).alias("static13_cq_holder_stability_concentration_high_w0p05")
    )
    candidate = "static13_cq_holder_stability_concentration_high_w0p05"
    score_frame = scored.select("date", "symbol", "static13_cq", candidate).sort(["date", "symbol"])
    loaded = baseline._prepare_loaded(base_scores)
    prepared, bindings = {}, {}
    for window, original in loaded["prepared_by_window"].items():
        item = loaded["p5"]._extend_prepared_with_panel(original, score_frame, [candidate])
        prepared[window] = item
        bindings[window] = {**loaded["score_binding"][window], candidate: baseline.r630.array_digest(item.market_data.fields[candidate])}
    loaded["prepared_by_window"], loaded["score_binding"], loaded["panel"] = prepared, bindings, score_frame
    diagnostics.update({"holder_source": holder_diag, "quarterly_flags": {"not_applicable": True}, "industry_breadth": {"not_applicable": True}, "baseline_reconstruction_max_abs_diff": max_diff, "factor_coverage_full": float(scored.select(pl.col("d6_holder_stability_concentration").is_not_null().mean()).item())})
    return loaded, diagnostics


def preregistration_payload(loaded: dict[str, Any], diagnostics: dict[str, Any]) -> dict[str, Any]:
    original = _base_module()
    previous_id = original.RESEARCH_ID
    original.RESEARCH_ID = RESEARCH_ID
    try:
        payload = original.preregistration_payload(loaded, diagnostics)
    finally:
        original.RESEARCH_ID = previous_id
    payload.update(
        research_id=RESEARCH_ID,
        research_type=RESEARCH_TYPE,
        runner=RUNNER,
        runner_sha256=baseline.sha256(ROOT / RUNNER),
        question="股东身份留存与前十名持股集中度联合变化，能否在 R714 当前对照上提高成本后收益？",
        hypothesis="若稳定持有与持续吸筹共同代表积极信息，高向 0.05 应改善训练三折平均年化超额和复合收益。",
        falsification_checks=[
            "训练两项增量未同时为正则不入选。",
            "名单不完整、公告日期缺失或季度断档时不得填补或跨季沿用。",
        ],
    )
    holder_digest = baseline.hashlib.sha256()
    for path in sorted((ROOT / "data/research/r87_sina_holder_full").glob("*.parquet")):
        holder_digest.update(path.name.encode() + b"\0" + baseline.sha256(path).encode())
    payload["input_hashes"].update({
        "r735_runner_sha256": baseline.sha256(ROOT / RUNNER),
        "holder_source_sha256": holder_digest.hexdigest(),
        "r735_test_sha256": baseline.sha256(ROOT / "backend/tests/test_research_r735_holder_stability_concentration.py"),
        "r735_plan_sha256": baseline.sha256(ROOT / PLAN),
        "r734_frozen_metadata_sha256": baseline.r710.runtime.verify_sidecar(
            baseline.PREREG.with_name("r734_holder_exiting_ownership_preregistration.json")
        ),
    })
    return payload


def report(metrics: dict[str, Any]) -> str:
    return _base_module().report(metrics).replace(
        "# R717 行业盈利改善广度 A1",
        "# R735 股东稳定性与集中度联合变化 D6",
    )


def study(loaded: dict[str, Any], diagnostics: dict[str, Any], frozen: dict[str, Any], digest: str) -> Any:
    m = _base_module()
    runs = m.formal_runs(loaded)
    metrics, attachments, _ = m.analyse(runs)
    metrics["design"] = frozen["parameters"]
    metrics["score_diagnostics"] = diagnostics
    result = baseline.r708.engine.ResearchResultEnvelope(
        research_id=RESEARCH_ID,
        research_type=RESEARCH_TYPE,
        runner=RUNNER,
        runner_sha256=frozen["runner_sha256"],
        preregistration_sha256=digest,
        generated_at=datetime.now().astimezone(),
        conclusion="diagnostic_only",
        metrics=metrics,
        gate_results={
            "new_formal_run_count": 24,
            "active_version": None,
            "selected_variant": metrics["selection"]["selected_variant"],
            "validation_confirmed": metrics["validation_confirmation"]["validation_confirmed"],
        },
        source_result_hashes=list(frozen["parameters"]["source_results"].values()),
        known_limits=LIMITS,
        negative_knowledge=["D6 联合检验身份留存与集中度变化，不单独使用 D1–D5 的单一方向。"],
        output_policy=baseline.r710.runtime.output_policy(),
    )
    return baseline.r708.engine.publish_research_artifacts(
        ROOT / "data",
        preregistration_path=PREREG,
        result=result,
        markdown=report(metrics),
        operation=PREFIX + "_published",
        attachments=attachments,
    )


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    for action in ("design-check", "freeze-preregistration", "preflight", "run"):
        group.add_argument("--" + action, action="store_true")
    args = parser.parse_args(argv)
    loaded, diagnostics = build_scores()
    if args.design_check:
        print(json.dumps({"runs": 24, "score_fingerprint": baseline.canonical_sha256(loaded["score_binding"]), "coverage": diagnostics["factor_coverage_full"], "quarterly": diagnostics["quarterly_flags"], "breadth": diagnostics["industry_breadth"]}, ensure_ascii=False))
        return
    if args.freeze_preregistration:
        raw = (json.dumps(preregistration_payload(loaded, diagnostics), ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()
        baseline.r710.source.engine._write_immutable(PREREG, raw)
        print(RESEARCH_ID, PREREG)
        return
    frozen = json.loads(PREREG.read_bytes())
    digest = baseline.r710.runtime.verify_sidecar(PREREG)
    current = preregistration_payload(loaded, diagnostics)
    if {**current, "created_at": frozen["created_at"]} != frozen:
        raise ValueError("R735 binding drift")
    if args.preflight:
        print(RESEARCH_ID, digest, "preflight pass")
        return
    publication = study(loaded, diagnostics, frozen, digest)
    print(json.dumps({"result": publication, "selection": publication["metrics"]["selection"], "validation": publication["metrics"]["validation_confirmation"]}, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
