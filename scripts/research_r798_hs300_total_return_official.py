#!/usr/bin/env python3
"""R798 audits HS300 price-only versus the official CSI 300 total-return index."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT / "scripts", ROOT / "backend"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import research_r714_financial_correction_replay as r714  # noqa: E402
import research_r775_r769_r768_blend as r775  # noqa: E402
import research_r776_r775_yearly_robustness as r776  # noqa: E402

RESEARCH_ID = "R798"
RESEARCH_TYPE = "derived_analysis_only"
PREFIX = "r798_hs300_total_return_official"
RUNNER = "scripts/research_r798_hs300_total_return_official.py"
TEST_FILE = "backend/tests/test_research_r798_hs300_total_return_official.py"
PLAN = "docs/research-audits/2026-12-19-r798-hs300-total-return-official-plan.md"
RESEARCH_PREREGISTRATION = f"data/factor_research/research/{PREFIX}_preregistration.json"
PREREG = ROOT / RESEARCH_PREREGISTRATION
SNAPSHOT_DIR = ROOT / "data/research/r798_hs300_total_return"
SNAPSHOT = SNAPSHOT_DIR / "h00300_total_return.parquet"
SNAPSHOT_MANIFEST = SNAPSHOT_DIR / "manifest.json"
R714_RESULT = ROOT / "data/factor_research/research/r714_financial_correction_replay_result.json"
R775_RESULT = ROOT / "data/factor_research/research/r775_r769_r768_blend_result.json"
R714_VARIANT = "static13_cq"
R775_VARIANT = "static13_cq_r769_r768_equal_blend"
WINDOW = "full"
COST = "2x"
OFFICIAL_SYMBOL = "H00300"
OFFICIAL_START = "20180526"
OFFICIAL_END = "20261105"
LIMITS = [
    "只确定性回放 R775/R714 的 full 2x，不新增回测、参数搜索或候选。",
    "H00300 是沪深300全收益指数（中证指数官网历史行情，经 akshare 快照），只用于替换价格指数基准口径。",
    "H00300 收盘价来自单一历史快照；不覆盖指数编制规则变化、成分权重或再平衡细节。",
    "只读审计不改变 R775/R714 的训练/验证状态，也不构成前向 OOS。",
]


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _verify_sidecar(path: Path) -> str:
    expected = path.with_name(path.name + ".sha256").read_text(encoding="ascii").split()[0]
    actual = _sha(path)
    if expected != actual:
        raise ValueError(f"sidecar mismatch: {path}")
    return actual


def _write_sidecar(path: Path) -> str:
    digest = _sha(path)
    path.with_name(path.name + ".sha256").write_text(f"{digest}  {path.name}\n", encoding="ascii")
    return digest


def official_returns(
    price_returns: Mapping[str, float],
    close_by_date: Mapping[str, float],
    first_date: str,
) -> dict[str, float]:
    """Return H00300 daily returns on the price-index trading calendar.

    ``price_returns`` is keyed by every replay date after ``first_date``; the
    base close is taken from ``first_date`` so extra index dates outside the
    replay calendar never leak into a return.
    """
    dates = sorted(price_returns)
    if not dates:
        raise ValueError("price returns are empty")
    missing = [day for day in [first_date, *dates] if day not in close_by_date]
    if missing:
        raise ValueError(f"official index missing replay dates: {missing[:5]}")
    previous = float(close_by_date[first_date])
    if previous <= 0.0:
        raise ValueError("official index base close must be positive")
    output: dict[str, float] = {}
    for day in dates:
        current = float(close_by_date[day])
        if current <= 0.0:
            raise ValueError(f"official index close must be positive: {day}")
        output[day] = current / previous - 1.0
        previous = current
    return output


def fetch_official_snapshot() -> dict[str, Any]:
    """Fetch the CSI 300 Total Return Index close series once into a snapshot."""
    import akshare as ak

    if SNAPSHOT.exists() or SNAPSHOT_MANIFEST.exists():
        raise FileExistsError(f"official snapshot already exists: {SNAPSHOT_DIR}")
    raw = ak.stock_zh_index_hist_csindex(
        symbol=OFFICIAL_SYMBOL,
        start_date=OFFICIAL_START,
        end_date=OFFICIAL_END,
    )
    if raw is None or len(raw) == 0:
        raise RuntimeError("empty H00300 response")
    frame = (
        pl.DataFrame(
            {
                "date": [str(value) for value in raw["日期"].tolist()],
                "close": [float(value) for value in raw["收盘"].tolist()],
            }
        )
        .with_columns(pl.col("date").str.to_date())
        .filter(pl.col("close").is_not_null() & (pl.col("close") > 0))
        .unique(subset=["date"], keep="first")
        .sort("date")
    )
    if frame.is_empty():
        raise RuntimeError("H00300 snapshot has no valid rows")
    SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)
    frame.write_parquet(SNAPSHOT)
    snapshot_sha = _write_sidecar(SNAPSHOT)
    manifest = {
        "schema_version": 1,
        "symbol": OFFICIAL_SYMBOL,
        "name": "沪深300全收益指数",
        "source": "akshare.stock_zh_index_hist_csindex",
        "vendor": "中证指数官网历史行情",
        "params": {
            "symbol": OFFICIAL_SYMBOL,
            "start_date": OFFICIAL_START,
            "end_date": OFFICIAL_END,
        },
        "fetched_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "rows": frame.height,
        "date_min": str(frame["date"].min()),
        "date_max": str(frame["date"].max()),
        "columns": ["date", "close"],
        "snapshot_path": str(SNAPSHOT.relative_to(ROOT)),
        "snapshot_sha256": snapshot_sha,
        "usage": "R798 only: replace the dividend-yield proxy benchmark with the official total-return index.",
    }
    SNAPSHOT_MANIFEST.write_text(
        json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8"
    )
    _write_sidecar(SNAPSHOT_MANIFEST)
    return manifest


def load_snapshot() -> dict[str, Any]:
    if not SNAPSHOT.is_file() or not SNAPSHOT_MANIFEST.is_file():
        raise FileNotFoundError(f"run --fetch-snapshot first: {SNAPSHOT_DIR}")
    snapshot_sha = _verify_sidecar(SNAPSHOT)
    _verify_sidecar(SNAPSHOT_MANIFEST)
    manifest = json.loads(SNAPSHOT_MANIFEST.read_text(encoding="utf-8"))
    if manifest.get("snapshot_sha256") != snapshot_sha:
        raise ValueError("snapshot manifest sha256 mismatch")
    frame = pl.read_parquet(SNAPSHOT)
    if {"date", "close"} - set(frame.columns):
        raise ValueError("official snapshot missing required columns")
    closes = {
        str(day)[:10]: float(close) for day, close in frame.select("date", "close").iter_rows()
    }
    return {"manifest": manifest, "close_by_date": closes, "sha256": snapshot_sha}


def excess_delta_pp(official_excess: float, price_excess: float) -> float:
    """Difference in annualized excess (official total return minus price index), in pp."""
    return round((float(official_excess) - float(price_excess)) * 100.0, 6)


def _replay(score_field: str, label: str, expected: Mapping[str, Any]) -> dict[str, Any]:
    return r776._replay(score_field, label, expected)


def _profile(replay: Mapping[str, Any], benchmark: Mapping[str, float]) -> dict[str, Any]:
    return r714.r708.aligned_profile(
        {"curve": replay["curve"], "trades": replay["trades"]}, benchmark
    )


def standard_validation() -> dict[str, Any]:
    return {
        "suite_version": "v1",
        "schema_version": 1,
        "status": "not_applicable",
        "reason": "只读基准口径审计，不产生新的参数选择。",
        "artifacts": [],
        "gbm": {"required": False, "status": "not_applicable", "reason": "无新路径选择"},
        "parameter_mc": {"required": False, "status": "not_applicable", "reason": "不重采样"},
    }


def build() -> dict[str, Any]:
    snapshot = load_snapshot()
    control = _replay(
        r775.CONTROL, "r798_control_full_2x", r776._source_row(R714_RESULT, R714_VARIANT)
    )
    candidate = _replay(
        r775.CANDIDATE, "r798_blend_full_2x", r776._source_row(R775_RESULT, R775_VARIANT)
    )
    price = control["hs300"]
    first_date = str(control["curve"][0]["date"])[:10]
    official = official_returns(price, snapshot["close_by_date"], first_date)
    if sorted(official) != sorted(price):
        raise RuntimeError("official total-return calendar is not aligned with the price index")
    coverage = len(official) / len(price) if price else 0.0
    metrics: dict[str, Any] = {
        "replay_audit": {
            "control": {
                "curve_sha256": control["curve_sha256"],
                "trades_sha256": control["trades_sha256"],
            },
            "candidate": {
                "curve_sha256": candidate["curve_sha256"],
                "trades_sha256": candidate["trades_sha256"],
            },
            "all_hashes_match": True,
            "new_backtests_executed": 0,
            "new_run_ids_created": 0,
        },
        "official_total_return": {
            "symbol": snapshot["manifest"].get("symbol"),
            "name": snapshot["manifest"].get("name"),
            "source": snapshot["manifest"].get("source"),
            "fetched_at": snapshot["manifest"].get("fetched_at"),
            "snapshot_sha256": snapshot["sha256"],
            "rows": snapshot["manifest"].get("rows"),
            "date_min": snapshot["manifest"].get("date_min"),
            "date_max": snapshot["manifest"].get("date_max"),
            "replay_dates": len(price),
            "aligned_dates": len(official),
            "coverage": coverage,
            "missing_dates": sorted(set(price) - set(official)),
            "first_replay_date": first_date,
        },
        "benchmarks": {
            "price_index": {
                "candidate": _profile(candidate, price),
                "control": _profile(control, price),
            },
            "official_total_return": {
                "candidate": _profile(candidate, official),
                "control": _profile(control, official),
            },
        },
        "standard_validation": standard_validation(),
    }
    price_candidate = metrics["benchmarks"]["price_index"]["candidate"]
    price_control = metrics["benchmarks"]["price_index"]["control"]
    official_candidate = metrics["benchmarks"]["official_total_return"]["candidate"]
    official_control = metrics["benchmarks"]["official_total_return"]["control"]
    metrics["deltas_pp"] = {
        "candidate_annualized_excess_delta_pp": excess_delta_pp(
            official_candidate["annualized_excess"], price_candidate["annualized_excess"]
        ),
        "control_annualized_excess_delta_pp": excess_delta_pp(
            official_control["annualized_excess"], price_control["annualized_excess"]
        ),
        "benchmark_cumulative_return_delta_pp": round(
            (official_candidate["benchmark_return"] - price_candidate["benchmark_return"]) * 100.0,
            6,
        ),
    }
    return metrics


def preregistration_payload(metrics: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": "用中证官方沪深300全收益指数 H00300 替代股息率代理后，R775/R714 的 full 2x 年化超额是多少？",
        "hypothesis": "官方全收益指数把股息再投资计入基准，价格指数口径的年化超额会被高估约一个 HS300 股息率；若官方全收益下超额仍为正，只更新基准披露口径，不改变 R775/R714 研究状态。",
        "study_scope": "research_only",
        "runner": RUNNER,
        "runner_sha256": _sha(ROOT / RUNNER),
        "data_source": "frozen_r714_r775_replay_and_csindex_H00300_snapshot",
        "input_hashes": {
            "r714_result_sha256": _verify_sidecar(R714_RESULT),
            "r775_result_sha256": _verify_sidecar(R775_RESULT),
            "r798_official_snapshot_sha256": _verify_sidecar(SNAPSHOT),
            "r798_snapshot_manifest_sha256": _verify_sidecar(SNAPSHOT_MANIFEST),
            "r798_runner_sha256": _sha(ROOT / RUNNER),
            "r798_test_sha256": _sha(ROOT / TEST_FILE),
            "r798_plan_sha256": _sha(ROOT / PLAN),
        },
        "parameters": {
            "plan": PLAN,
            "window": WINDOW,
            "cost": COST,
            "replay_count": 2,
            "benchmarks": ["price_index", "official_total_return"],
            "official_index": OFFICIAL_SYMBOL,
            "standard_validation": metrics["standard_validation"],
        },
        "sample": {"universe": "R630 fixed 283 symbols", "cutoff": "2026-11-05"},
        "execution": {
            "cost_multiplier": 2.0,
            "cost_stress_multiplier": 3.0,
            "cost_warning_multiplier": 5.0,
            "leverage": "none",
            "matching": "open_t+1",
            "max_exposure_pct": 1.0,
        },
        "gates": {
            "replay_count": 2,
            "new_backtests_executed": 0,
            "new_run_ids_created": 0,
            "all_curve_hashes_match": True,
            "all_trade_hashes_match": True,
            "factor_promoted": False,
            "active_version": None,
            "known_limits": LIMITS,
        },
        "falsification_checks": [
            "两条重放曲线/成交 SHA 必须与冻结结果一致。",
            "H00300 快照必须覆盖全部重放交易日，缺失任一日不发布。",
            "只读审计不改变 R775/R714 的训练/验证状态。",
        ],
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }


def render_markdown(metrics: dict[str, Any]) -> str:
    official = metrics["official_total_return"]
    price_candidate = metrics["benchmarks"]["price_index"]["candidate"]
    price_control = metrics["benchmarks"]["price_index"]["control"]
    official_candidate = metrics["benchmarks"]["official_total_return"]["candidate"]
    official_control = metrics["benchmarks"]["official_total_return"]["control"]
    deltas = metrics["deltas_pp"]
    lines = [
        "# R798 HS300 价格指数 vs 官方全收益指数审计",
        "",
        "确定性重放 R775/R714 full 2x；曲线/成交 SHA 全部匹配。",
        "",
        "## 官方全收益指数快照",
        "",
        f"- 代码：{official['symbol']}（{official['name']}）",
        f"- 来源：{official['source']}；抓取时间：{official['fetched_at']}",
        f"- 快照区间：{official['date_min']} .. {official['date_max']}，{official['rows']} 行；SHA-256：`{official['snapshot_sha256']}`",
        f"- 日期对齐：{official['aligned_dates']}/{official['replay_dates']}（{official['coverage']:.2%}），缺失 {len(official['missing_dates'])} 天",
        "",
        "## 基准结果",
        "",
        "| 基准 | R775 年化超额 | R714 年化超额 |",
        "|---|---:|---:|",
        f"| 000300.SH 价格指数 | {price_candidate['annualized_excess']:.2%} | {price_control['annualized_excess']:.2%} |",
        f"| H00300 官方全收益指数 | {official_candidate['annualized_excess']:.2%} | {official_control['annualized_excess']:.2%} |",
        f"| 差（全收益 − 价格，pp） | {deltas['candidate_annualized_excess_delta_pp']:+.2f} | {deltas['control_annualized_excess_delta_pp']:+.2f} |",
        "",
        "## 限制",
        "",
        *["- " + item for item in LIMITS],
        "",
    ]
    return "\n".join(lines)


def run_study() -> dict[str, Any]:
    from app.factor_research.research_contract import (
        ResearchResultEnvelope,
        publish_research_artifacts,
    )

    metrics = build()
    prereg = json.loads(PREREG.read_bytes())
    if prereg["runner_sha256"] != _sha(ROOT / RUNNER):
        raise ValueError("R798 runner hash changed")
    result = ResearchResultEnvelope(
        research_id=RESEARCH_ID,
        research_type=RESEARCH_TYPE,
        runner=RUNNER,
        runner_sha256=prereg["runner_sha256"],
        preregistration_sha256=_verify_sidecar(PREREG),
        generated_at=datetime.now().astimezone(),
        conclusion="diagnostic_only",
        gate_results={
            "replay_count": 2,
            "new_backtests_executed": 0,
            "new_run_ids_created": 0,
            "all_curve_hashes_match": True,
            "all_trade_hashes_match": True,
            "factor_promoted": False,
            "active_version": None,
        },
        metrics=metrics,
        source_result_hashes=[_verify_sidecar(R714_RESULT), _verify_sidecar(R775_RESULT)],
        known_limits=LIMITS,
        negative_knowledge=[
            "价格指数基准不含股息，不能把价格指数超额直接当作全收益超额；官方 H00300 口径下应使用全收益超额披露。"
        ],
        output_policy={
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
    )
    published = publish_research_artifacts(
        ROOT / "data",
        preregistration_path=PREREG,
        result=result,
        markdown=render_markdown(metrics),
        operation=PREFIX + "_published",
    )
    return {
        "ledger_record_id": published.ledger_record_id,
        "result_sha256": published.result_sha256,
        "markdown_sha256": published.markdown_sha256,
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    for action in ("design-check", "fetch-snapshot", "freeze-preregistration", "preflight", "run"):
        group.add_argument("--" + action, action="store_true")
    args = parser.parse_args(argv)
    if args.fetch_snapshot:
        print(json.dumps(fetch_official_snapshot(), ensure_ascii=False))
        return
    if args.design_check:
        print(json.dumps(build(), ensure_ascii=False))
        return
    if args.freeze_preregistration:
        from app.factor_research.research_contract import ResearchPreregistration

        metrics = build()
        payload = preregistration_payload(metrics)
        ResearchPreregistration.model_validate(payload)
        raw = (json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()
        r714.r710.source.engine._write_immutable(PREREG, raw)
        print(RESEARCH_ID, PREREG, _verify_sidecar(PREREG))
        return
    if args.preflight:
        if json.loads(PREREG.read_bytes())["runner_sha256"] != _sha(ROOT / RUNNER):
            raise ValueError("R798 runner hash changed")
        print(RESEARCH_ID, _verify_sidecar(PREREG), "preflight pass")
        return
    print(json.dumps(run_study(), ensure_ascii=False))


if __name__ == "__main__":
    main()
