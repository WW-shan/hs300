#!/usr/bin/env python3
"""R801A: price-completeness sensitivity audit for R790 survivorship bias."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import struct
import sys
from collections.abc import Mapping, Sequence
from datetime import date, datetime
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT / "scripts", ROOT / "backend"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import research_r801_survivorship_audit_full as r801  # noqa: E402

RESEARCH_ID = "R801A"
RESEARCH_TYPE = "diagnostic_simulation"
PREFIX = "r801a_survivorship_price_recheck"
RUNNER = f"scripts/research_{PREFIX}.py"
TEST_FILE = f"backend/tests/test_research_{PREFIX}.py"
PLAN = f"docs/research-audits/2026-12-19-{PREFIX}-plan.md"
PREREG = ROOT / f"data/factor_research/research/{PREFIX}_preregistration.json"
R630_RESULT = ROOT / "data/factor_research/research/r630_fixed_current_universe_evaluation_result.json"
R790_RESULT = ROOT / "data/factor_research/research/r790_survivorship_audit_result.json"
R801_DRAFT_PREREG = ROOT / "data/factor_research/research/r801_survivorship_audit_full_preregistration.json"
MEMBERSHIP = ROOT / "data/research/r381_membership/daily_snapshots.parquet"
KLINE = ROOT / "data/kline_daily_enriched"
SUPPLEMENT = ROOT / "data/research/r797_membership_price_supplement/part.parquet"
SUPPLEMENT_MANIFEST = SUPPLEMENT.with_name("manifest.json")
START = date(2022, 5, 5)
END = date(2026, 11, 5)

SEEN_R801_INITIAL = {
    "current_fixed_annualized_return": 0.1448,
    "historical_all_annualized_return": 0.0496,
    "bias_pp_per_year": 9.52,
    "status": "seen_before_R801A_freeze",
}
LIMITS = [
    "R801A 已见 R801 初算数字，属于历史方法敏感性诊断，不是盲测、独立确认或新 alpha 证据。",
    "R381 daily_snapshots 是 reconstruction_proxy，不是严格历史 vintage；query_date 的成员变化没有可核验的盘前公开时点。",
    "按 R790 原口径，同日成员与有价者日收益均值；缺价/停牌记录从当天分母剔除并重分配，不填零。",
    "价格间断时使用该标的相邻可用 close 的累计变动，未建模停牌期间现金、退市终值或复牌成交。",
    "组合画像是 gross、零建模成本的等权收益 proxy；2x/3x/5x 成本标签均为不适用，不是成本后结果。",
    "R797 补齐价格为 Tencent hfq 重锚 qfq 等价序列，与本地 enriched 复权链可能有口径和取整差异。",
    "历史成员并集与当前固定池日期轴必须取共同实际收益日；不把价格额外日期当作成员组合收益日。",
]


def _sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _verify_sidecar(path: Path) -> str:
    sidecar = path.with_name(path.name + ".sha256")
    if not sidecar.is_file():
        raise FileNotFoundError(f"missing sidecar: {sidecar}")
    expected = sidecar.read_text(encoding="ascii").split()[0]
    actual = _sha(path)
    if expected != actual:
        raise ValueError(f"sidecar mismatch: {path}")
    return actual


def _canonical_sha256(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def price_content_sha256(frame: pl.DataFrame) -> str:
    """Hash merged symbol/date/close values independent of row order."""
    required = {"symbol", "date", "close"}
    if not required.issubset(frame.columns):
        raise ValueError(f"price frame missing columns: {sorted(required - set(frame.columns))}")
    normal = (
        frame.select("symbol", "date", "close")
        .with_columns(
            pl.col("symbol").cast(pl.Utf8),
            pl.col("date").cast(pl.Utf8),
            pl.col("close").cast(pl.Float64),
        )
        .sort(["symbol", "date"])
    )
    if normal.filter(pl.any_horizontal(pl.all().is_null())).height:
        raise ValueError("price frame contains null binding values")
    if normal.filter(~pl.col("close").is_finite()).height:
        raise ValueError("price frame contains non-finite close")
    records = [
        [row["symbol"], row["date"], struct.pack(">d", float(row["close"])).hex()]
        for row in normal.iter_rows(named=True)
    ]
    return _canonical_sha256({"columns": ["symbol", "date", "close"], "rows": records})


def _write_immutable(path: Path, raw: bytes) -> None:
    if path.exists() or path.with_name(path.name + ".sha256").exists():
        raise FileExistsError(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    if temporary.exists():
        temporary.unlink()
    with temporary.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    try:
        os.link(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
    path.with_name(path.name + ".sha256").write_text(
        f"{hashlib.sha256(raw).hexdigest()}  {path.name}\n", encoding="ascii"
    )


def source_files() -> dict[str, Path]:
    candidates = {
        "r381_membership": MEMBERSHIP,
        "r630_result": R630_RESULT,
        "r797_supplement": SUPPLEMENT,
        "r797_manifest": SUPPLEMENT_MANIFEST,
        "r790_result": R790_RESULT,
        "r801_draft_preregistration": R801_DRAFT_PREREG,
        "r801a_runner": ROOT / RUNNER,
        "r801a_plan": ROOT / PLAN,
    }
    return {key: path for key, path in candidates.items() if path.is_file()}


def _source_hashes(files: Mapping[str, Path]) -> dict[str, str]:
    return {key: _sha(path) for key, path in sorted(files.items())}


def _read_current_symbols() -> list[str]:
    payload = json.loads(R630_RESULT.read_text(encoding="utf-8"))
    symbols = payload["metrics"]["universe"]["selected_symbols"]
    return sorted({str(symbol) for symbol in symbols})


def _read_prices(symbols: Sequence[str]) -> pl.DataFrame:
    enriched = (
        pl.scan_parquet(str(KLINE / "date=*/part.parquet"), extra_columns="ignore")
        .select("symbol", "date", "close")
        .filter(pl.col("symbol").is_in(list(symbols)))
        .collect()
    )
    supplement = pl.DataFrame(schema={"symbol": pl.Utf8, "date": pl.Utf8, "close": pl.Float64})
    if SUPPLEMENT.is_file():
        supplement = pl.read_parquet(SUPPLEMENT).select("symbol", "date", "close").filter(
            pl.col("symbol").is_in(list(symbols))
        )
    merged = r801.merge_close_frames(enriched, supplement).with_columns(
        pl.col("symbol").cast(pl.Utf8),
        pl.col("date").cast(pl.Date),
        pl.col("close").cast(pl.Float64),
    ).filter(pl.col("date").is_between(START, END))
    if merged.filter(pl.col("close") <= 0).height:
        raise ValueError("merged prices contain non-positive close")
    return merged.unique(subset=["symbol", "date"], keep="first").sort(["symbol", "date"])


def _read_membership() -> pl.DataFrame:
    return (
        pl.read_parquet(MEMBERSHIP)
        .select("query_date", "symbol")
        .with_columns(pl.col("query_date").cast(pl.Date), pl.col("symbol").cast(pl.Utf8))
        .filter(pl.col("query_date").is_between(START, END))
        .unique(subset=["query_date", "symbol"], keep="last")
        .sort(["query_date", "symbol"])
    )


def _prepare_inputs() -> dict[str, Any]:
    membership = _read_membership()
    symbols = sorted(set(membership["symbol"].to_list()))
    prices = _read_prices(symbols)
    if prices.is_empty():
        raise RuntimeError("R801A no merged prices")
    price_hash = price_content_sha256(prices)
    price_dates = sorted(set(prices["date"].to_list()))
    membership_dates = sorted(set(membership["query_date"].to_list()))
    pair_frame = prices.with_columns(
        pl.col("date").shift(1).over("symbol").alias("previous_observation_date"),
        pl.col("close").shift(1).over("symbol").alias("previous_close"),
    ).filter(pl.col("previous_close").is_not_null())
    pair_dates = sorted(set(pair_frame["date"].to_list()))
    common_axis = sorted(set(pair_dates) & set(membership_dates))
    previous_session: dict[date, date | None] = {}
    for index, day in enumerate(membership_dates):
        previous_session[day] = membership_dates[index - 1] if index else None
    current = _read_current_symbols()
    fixed = pl.DataFrame({"query_date": common_axis}).join(
        pl.DataFrame({"symbol": current}), how="cross"
    ).select("query_date", "symbol")
    groups = {
        "historical_all": membership,
        "historical_current_intersection": membership.filter(pl.col("symbol").is_in(current)),
        "current_fixed": fixed,
        "historical_only": membership.filter(~pl.col("symbol").is_in(current)),
    }
    return {
        "membership": membership,
        "prices": prices,
        "pair_frame": pair_frame,
        "groups": groups,
        "current": current,
        "membership_dates": membership_dates,
        "price_dates": price_dates,
        "pair_dates": pair_dates,
        "common_axis": common_axis,
        "previous_session": previous_session,
        "price_content_sha256": price_hash,
    }


def _coverage(group: pl.DataFrame, inputs: Mapping[str, Any]) -> dict[str, Any]:
    axis = inputs["common_axis"]
    expected = group.filter(pl.col("query_date").is_in(axis))
    pairs = inputs["pair_frame"].filter(pl.col("date").is_in(axis)).rename({"date": "query_date"})
    valid = expected.join(
        pairs.select("query_date", "symbol", "previous_observation_date"),
        on=["query_date", "symbol"],
        how="inner",
    )
    missing = expected.join(
        pairs.select("query_date", "symbol"), on=["query_date", "symbol"], how="anti"
    )
    n_by_date = valid.group_by("query_date").len().sort("query_date")
    gap_pairs = sum(
        row["previous_observation_date"] != inputs["previous_session"].get(row["query_date"])
        for row in valid.iter_rows(named=True)
    )
    return {
        "expected_member_records": expected.height,
        "valid_member_records": valid.height,
        "missing_member_records": missing.height,
        "missing_symbols": missing["symbol"].unique().sort().to_list(),
        "effective_n_min": int(n_by_date["len"].min()) if n_by_date.height else 0,
        "effective_n_max": int(n_by_date["len"].max()) if n_by_date.height else 0,
        "effective_n_mean": round(float(n_by_date["len"].mean()), 6) if n_by_date.height else 0.0,
        "gap_pairs": int(gap_pairs),
    }


def _design(inputs: Mapping[str, Any]) -> dict[str, Any]:
    group_coverage = {name: _coverage(group, inputs) for name, group in inputs["groups"].items()}
    date_axis = [str(day) for day in inputs["common_axis"]]
    return {
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "post_hoc": True,
        "seen_r801_initial": SEEN_R801_INITIAL,
        "coverage": {
            "groups": group_coverage,
            "membership_dates": [str(day) for day in inputs["membership_dates"]],
            "price_dates": [str(day) for day in inputs["price_dates"]],
            "price_pair_dates": [str(day) for day in inputs["pair_dates"]],
            "common_return_axis": {"dates": date_axis, "count": len(date_axis), "sha256": _canonical_sha256(date_axis)},
            "price_pair_dates_without_membership": [
                str(day) for day in sorted(set(inputs["pair_dates"]) - set(inputs["membership_dates"]))
            ],
            "membership_dates_without_price_pairs": [
                str(day) for day in sorted(set(inputs["membership_dates"]) - set(inputs["pair_dates"]))
            ],
        },
        "price_binding": {
            "rows": inputs["prices"].height,
            "symbols": inputs["prices"]["symbol"].n_unique(),
            "content_sha256": inputs["price_content_sha256"],
        },
        "return_basis": "gross_observed_member_mean_proxy",
        "cost_labels": {
            label: {"multiplier": 1.0, "status": "not_applicable_gross_no_cost_model"}
            for label in ("2x", "3x", "5x")
        },
    }


def design_check() -> tuple[dict[str, Any], dict[str, Any]]:
    inputs = _prepare_inputs()
    return inputs, _design(inputs)


def _profile(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    return r801._profile(rows)


def _returns_for_group(group: pl.DataFrame, inputs: Mapping[str, Any], axis: Sequence[date]) -> list[dict[str, Any]]:
    prices = inputs["pair_frame"].filter(pl.col("date").is_in(list(axis)))
    joined = group.join(
        prices.select("symbol", "date", "close", "previous_close"),
        left_on=["symbol", "query_date"], right_on=["symbol", "date"], how="inner"
    ).with_columns((pl.col("close") / pl.col("previous_close") - 1.0).alias("ret"))
    daily = joined.group_by("query_date").agg(pl.col("ret").mean().alias("ret"), pl.len().alias("n")).sort("query_date")
    return [
        {"date": str(row["query_date"]), "ret": float(row["ret"]), "n": int(row["n"])}
        for row in daily.iter_rows(named=True)
    ]


def build(inputs: Mapping[str, Any] | None = None, design: Mapping[str, Any] | None = None) -> dict[str, Any]:
    if inputs is None:
        inputs = _prepare_inputs()
    if design is None:
        design = _design(inputs)
    coverage = dict(design["coverage"])
    all_daily = {
        name: _returns_for_group(group, inputs, inputs["common_axis"])
        for name, group in inputs["groups"].items()
    }
    date_sets = {name: {row["date"] for row in daily} for name, daily in all_daily.items()}
    available_dates = [
        day for day in inputs["common_axis"]
        if all(str(day) in date_sets[name] for name in all_daily)
    ]
    series: dict[str, Any] = {}
    for name, daily in all_daily.items():
        daily = [row for row in daily if row["date"] in {str(day) for day in available_dates}]
        series[name] = {
            "gross_profile": _profile(daily),
            "daily_gross_mean_returns": daily,
            "cost_basis": "gross_no_cost_model",
        }
    coverage["common_return_axis"]["profile_dates"] = [str(day) for day in available_dates]
    coverage["common_return_axis"]["profile_count"] = len(available_dates)
    coverage["common_return_axis"]["profile_sha256"] = _canonical_sha256([str(day) for day in available_dates])
    return {
        "post_hoc": True,
        "seen_r801_initial": SEEN_R801_INITIAL,
        "return_basis": "gross_observed_member_mean_proxy",
        "coverage": coverage,
        "price_binding": design["price_binding"],
        "cost_labels": design["cost_labels"],
        "series": series,
        "standard_validation": {
            "suite_version": "v1", "schema_version": 1, "status": "not_applicable",
            "reason": "历史方法敏感性诊断，无参数选择或重采样。", "artifacts": [],
            "gbm": {"required": False, "status": "not_applicable", "reason": "无路径选择"},
            "parameter_mc": {"required": False, "status": "not_applicable", "reason": "无参数选择"},
        },
    }


def preregistration_payload(inputs: Mapping[str, Any], design: Mapping[str, Any]) -> dict[str, Any]:
    hashes = _source_hashes(source_files())
    hashes.update({
        "merged_price_content_sha256": inputs["price_content_sha256"],
        "common_return_axis_sha256": design["coverage"]["common_return_axis"]["sha256"],
    })
    return {
        "schema_version": 1, "research_id": RESEARCH_ID, "research_type": RESEARCH_TYPE,
        "question": "R797 补齐历史成员价格后，R790 固定池幸存者偏差的历史方法敏感性有多大？",
        "hypothesis": "补价可能改变 R790 的偏差量级；本轮只记录方向和量级敏感性，不预设正负方向，也不把结果作为可交易 alpha。",
        "study_scope": "research_only", "runner": RUNNER, "runner_sha256": _sha(ROOT / RUNNER),
        "data_source": "R630/R790/R801 frozen artifacts + R381 reconstruction_proxy membership + R797 historical price supplement + local enriched close",
        "input_hashes": hashes,
        "parameters": {
            "plan": PLAN, "window": {"start": str(START), "end": str(END)}, "equal_weight": True,
            "same_day_membership": True, "return_basis": "gross_observed_member_mean_proxy", "post_hoc": True,
            "seen_r801_initial": SEEN_R801_INITIAL, "design_coverage": design["coverage"],
            "design_price_binding": design["price_binding"], "design_sha256": _canonical_sha256(design),
            "cost_labels": design["cost_labels"],
            "cost_semantics": "gross_no_cost_model; 2x/3x/5x labels not applicable",
            "standard_validation": {
                "suite_version": "v1", "schema_version": 1, "status": "not_applicable", "reason": "诊断无选参。", "artifacts": [],
                "gbm": {"required": False, "status": "not_applicable", "reason": "无路径选择"},
                "parameter_mc": {"required": False, "status": "not_applicable", "reason": "无参数选择"},
            },
        },
        "sample": {"universe": "R630 fixed 283 vs R381 historical membership", "cutoff": str(END)},
        "execution": {
            "cost_multiplier": 1.0, "cost_stress_multiplier": 1.0, "cost_warning_multiplier": 1.0,
            "leverage": "none",
            "matching": "daily_close_equal_weight_gross_proxy", "max_exposure_pct": 1.0,
        },
        "gates": {"new_backtests_executed": 0, "new_run_ids_created": 0, "factor_promoted": False, "active_version": None, "known_limits": LIMITS},
        "falsification_checks": ["设计和冻结入口不得计算收益画像。", "preflight 必须重算并核对 merged symbol/date/close 内容 hash。", "四组画像只能使用共同实际收益日，不对缺价填零。"],
        "output_policy": {"active_version": None, "orders_generated": False, "paper_target_generated": False, "production_enabled": False},
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }


def _load_prereg() -> dict[str, Any]:
    if not PREREG.is_file():
        raise FileNotFoundError(PREREG)
    _verify_sidecar(PREREG)
    payload = json.loads(PREREG.read_text(encoding="utf-8"))
    if payload.get("runner_sha256") != _sha(ROOT / RUNNER):
        raise ValueError("runner_sha256 mismatch")
    return payload


def preflight() -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    payload = _load_prereg()
    expected = payload.get("input_hashes", {})
    for key, actual in _source_hashes(source_files()).items():
        if expected.get(key) != actual:
            raise ValueError(f"{key} binding mismatch")
    # Validate frozen source bytes before loading any parquet input.  This keeps
    # a stale/corrupt source binding fail-closed with the binding error rather
    # than allowing a malformed artifact to surface as a parser exception.
    inputs = _prepare_inputs()
    if expected.get("merged_price_content_sha256") != inputs["price_content_sha256"]:
        raise ValueError("merged_price_content_sha256 binding mismatch")
    design = _design(inputs)
    expected_design = payload.get("parameters", {}).get("design_sha256")
    if expected_design and expected_design != _canonical_sha256(design):
        raise ValueError("design coverage binding mismatch")
    return payload, inputs, design


def freeze_preregistration() -> None:
    inputs, design = design_check()
    from app.factor_research.research_contract import ResearchPreregistration

    payload = preregistration_payload(inputs, design)
    ResearchPreregistration.model_validate(payload)
    raw = (json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()
    _write_immutable(PREREG, raw)
    print(RESEARCH_ID, PREREG, _verify_sidecar(PREREG))


def run_study() -> dict[str, Any]:
    from app.factor_research.research_contract import (
        ResearchResultEnvelope,
        publish_research_artifacts,
    )

    prereg, inputs, design = preflight()
    metrics = build(inputs, design)
    result = ResearchResultEnvelope(
        research_id=RESEARCH_ID, research_type=RESEARCH_TYPE, runner=RUNNER,
        runner_sha256=prereg["runner_sha256"], preregistration_sha256=_verify_sidecar(PREREG),
        generated_at=datetime.now().astimezone(), conclusion="diagnostic_only",
        gate_results={"new_backtests_executed": 0, "new_run_ids_created": 0, "portfolio_backtest_executed": False, "factor_promoted": False, "active_version": None},
        metrics=metrics,
        source_result_hashes=[prereg["input_hashes"].get("r630_result", _sha(R630_RESULT)), prereg["input_hashes"].get("r790_result", _sha(R790_RESULT))],
        known_limits=LIMITS,
        negative_knowledge=["R801A 只记录补齐价格后的历史方法敏感性，不对幸存者偏差方向或 alpha 可交易性作无条件判断。"],
        output_policy={"active_version": None, "orders_generated": False, "paper_target_generated": False, "production_enabled": False},
    )
    published = publish_research_artifacts(ROOT / "data", preregistration_path=PREREG, result=result, markdown=render_markdown(metrics), operation=PREFIX + "_published")
    return {"ledger_record_id": published.ledger_record_id, "result_sha256": published.result_sha256, "markdown_sha256": published.markdown_sha256}


def render_markdown(metrics: Mapping[str, Any]) -> str:
    lines = ["# R801A 补齐历史成员价格后的幸存者偏差方法敏感性", "", "本报告是在 R801 初算数字已被看见后建立的历史诊断，不是盲测、独立确认或可交易回测。", "", "## 口径与限制", "", *["- " + item for item in LIMITS], "", "## 四组 gross 等权画像", "", "|组合|年化收益|累计收益|最大回撤|Sharpe|观测日|", "|---|---:|---:|---:|---:|---:|"]
    for name, row in metrics["series"].items():
        profile = row["gross_profile"]
        lines.append(f"|{name}|{profile['annualized_return']:.2%}|{profile['total_return']:.2%}|{profile['max_drawdown']:.2%}|{profile['sharpe']:.2f}|{profile['observations']}|")
    lines.extend(["", "成本标签：2x/3x/5x 均为 gross、成本模型不适用，未扣除手续费、滑点或冲击。", ""])
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    for action in ("design-check", "freeze-preregistration", "preflight", "run"):
        group.add_argument("--" + action, action="store_true")
    args = parser.parse_args(argv)
    if args.design_check:
        _, design = design_check()
        print(json.dumps(design, ensure_ascii=False))
    elif args.freeze_preregistration:
        freeze_preregistration()
    elif args.preflight:
        _, _, design = preflight()
        print(json.dumps({"research_id": RESEARCH_ID, "price_content_sha256": design["price_binding"]["content_sha256"], "preflight": "pass"}, ensure_ascii=False))
    else:
        print(json.dumps(run_study(), ensure_ascii=False))


if __name__ == "__main__":
    main()
