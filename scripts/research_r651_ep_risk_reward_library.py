#!/usr/bin/env python3
"""R651: EP-gated candidates 的风险调整后收益审计与研究因子集登记。

本 runner 属于 attribution：只读取 R630/R644/R645/R648B 冻结结果、
R646/R647 归因子时段结论，以及对应冻结 manifest/prepared matrix。
曲线在内存中确定性重建并逐条核对 curve_sha256；不调用
run_with_evidence、不写入新的 backtest manifest/run_id、不选参、不晋升。
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import os
import sys
import time
import traceback
from collections.abc import Iterable, Mapping, Sequence
from datetime import date, datetime
from functools import cache, lru_cache
from pathlib import Path
from typing import Any

import numpy as np


def _project_root() -> Path:
    return Path(__file__).resolve().parents[1]


def _ensure_backend_path() -> None:
    backend = str(_project_root() / "backend")
    if backend not in sys.path:
        sys.path.insert(0, backend)


_ensure_backend_path()

from app.factor_research.automation import audit_research_bindings  # noqa: E402
from app.factor_research.catalog import (  # noqa: E402
    build_catalog,
    load_latest_catalog,
    save_catalog,
)
from app.factor_research.incremental import portfolio_gate  # noqa: E402
from app.factor_research.ledger import ResearchLedger  # noqa: E402
from app.factor_research.locking import (  # noqa: E402
    FileLockUnavailableError,
    atomic_write_sidecar,
)
from app.factor_research.references import ReferenceResolver  # noqa: E402
from app.factor_research.research_contract import (  # noqa: E402
    ResearchPreregistration,
    ResearchResultEnvelope,
    publish_research_artifacts,
    validate_result_for_preregistration,
)
from app.factor_research.scoring_adapter import factor_set_to_scoring  # noqa: E402
from app.factor_research.sets import FactorSetStore  # noqa: E402
from app.factors.store import load_runtime_registry  # noqa: E402

RESEARCH_TYPE = "attribution"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r651_ep_risk_reward_library_preregistration.json"
)


def _paths() -> dict[str, Path]:
    root = _project_root()
    research = root / "data" / "factor_research" / "research"
    return {
        "root": root,
        "data": root / "data",
        "research": research,
        "prereg": root / RESEARCH_PREREGISTRATION,
        "result": research / "r651_ep_risk_reward_library_result.json",
        "markdown": research / "r651_ep_risk_reward_library_result.md",
        "attempt": research / "r651_attempt1_failure.json",
        "r630_result": research / "r630_fixed_current_universe_evaluation_result.json",
        "r630_prereg": research / "r630_fixed_current_universe_evaluation_preregistration.json",
        "r630_runner": root / "scripts" / "research_r630_fixed_current_universe_evaluation.py",
        "r644_result": research / "r644_bk6_confirmation_result.json",
        "r644_prereg": research / "r644_bk6_confirmation_preregistration.json",
        "r644_runner": root / "scripts" / "research_r644_bk6_confirmation.py",
        "r645_result": research / "r645_ep_injection_boundary_result.json",
        "r645_prereg": research / "r645_ep_injection_boundary_preregistration.json",
        "r645_runner": root / "scripts" / "research_r645_ep_injection_boundary.py",
        "r646_result": research / "r646_bk6_subperiod_robustness_result.json",
        "r646_prereg": research / "r646_bk6_subperiod_robustness_preregistration.json",
        "r646_runner": root / "scripts" / "research_r646_bk6_subperiod_robustness.py",
        "r647_result": research / "r647_k6w15_subperiod_robustness_result.json",
        "r647_prereg": research / "r647_k6w15_subperiod_robustness_preregistration.json",
        "r647_runner": root / "scripts" / "research_r647_k6w15_subperiod_robustness.py",
        "r648b_result": research / "r648b_value_factor_generalization_result.json",
        "r648b_prereg": research / "r648b_value_factor_generalization_preregistration.json",
        "r648b_runner": root / "scripts" / "research_r648b_value_factor_generalization.py",
        "kline": root / "data" / "kline_daily_enriched",
        "index_daily": root / "data" / "kline_index_daily",
        "index_enriched": root / "data" / "kline_index_enriched",
        "industry": research / "r526_unified_pit_bundle_window" / "industry_history.parquet",
        "ep_definition": root / "data" / "user_data" / "custom_factors" / "uf_ep_roe_pb.json",
        "cash_quality_definition": root / "data" / "user_data" / "custom_factors" / "uf_cash_quality.json",
        "field_taxonomy": root / "data" / "factor_research" / "catalog" / "field_taxonomy.json",
        "historical_aliases": root / "data" / "factor_research" / "catalog" / "historical_aliases.json",
        "core_v1_head": root / "data" / "factor_research" / "sets" / "core_v1" / "head.json",
        "core_v1_version": root / "data" / "factor_research" / "sets" / "core_v1" / "versions" / "v0002.json",
    }


def _constants() -> dict[str, Any]:
    return {
        "research_id": "R651",
        "runner": "scripts/research_r651_ep_risk_reward_library.py",
        "benchmark": "000300.SH",
        "windows": {
            "full": (date(2022, 5, 5), date(2026, 11, 5)),
            "train": (date(2022, 5, 5), date(2024, 12, 31)),
            "validation": (date(2025, 1, 1), date(2025, 10, 13)),
            "recent": (date(2025, 10, 14), date(2026, 11, 5)),
        },
        "costs": {
            "full": ("2x", "3x", "5x"),
            "train": ("2x", "3x"),
            "validation": ("2x", "3x"),
            "recent": ("2x", "3x"),
        },
        "candidates": {
            "static_equal": {
                "label": "R630 static13 / static_equal",
                "source": "r630",
                "source_variant": "static_equal",
                "prepared": "r645",
                "score_field": "core_score",
            },
            "conditional_equal": {
                "label": "R630 conditional_equal",
                "source": "r630",
                "source_variant": "conditional_equal",
                "prepared": "r645",
                "score_field": "score",
            },
            "bk6": {
                "label": "R644 B_K6",
                "source": "r644",
                "source_variant": "conditional_state_ep_b_k6",
                "prepared": "r645",
                "score_field": "r645_conditional_state_ep_b_k6_w1p0_score",
            },
            "ep_k6w15": {
                "label": "R645 K6 / w1.5（首选）",
                "source": "r645",
                "source_variant": "conditional_state_ep_b_k6_w1p5",
                "prepared": "r645",
                "score_field": "r645_conditional_state_ep_b_k6_w1p5_score",
            },
            "cash_quality_k6w15": {
                "label": "R648B cash_quality K6 / w1.5",
                "source": "r648b",
                "source_variant": "conditional_state_cash_quality_b_k6_w1p5",
                "prepared": "r648b",
                "score_field": "r648b_conditional_state_cash_quality_b_k6_w1p5_score",
            },
        },
        "primary_candidate": "ep_k6w15",
        "baseline_candidate": "static_equal",
        "expected_source_hashes": {
            "r630": "76dcd7b462c2ddaa6379b997d69a4d19747f88413d23f17c46a95922cef07c7b",
            "r644": "0752d8959d280c708020305772a32b9a81026c9a3366016e7de880e09907beca",
            "r645": "baea373f9109cd0eccc44eb096387bd86d1040f913dacb4948551464053bfb5e",
            "r646": "aa82e6ee408931d9bb568c01721cb1764c2f156226339438acd8d7bec5d9704d",
            "r647": "a4f54f6481618fa60b20363fa37a2732435e21f9f14a3498552b1ee60d201450",
            "r648b": "17bd1b367adda2fec4fd5f33150ded79a0fd06c8893f545e74cc9be376c12a84",
        },
        "factor_set": {
            "set_id": "research_ep_gated_v1",
            "factor_id": "uf_ep_roe_pb",
            "direction": "high",
            "research_weight": 1.5,
            "strategy_layer_rule": "n_active_factors >= 6 -> EP research overlay on; otherwise off",
            "base_set_id": "core_v1",
            "base_set_version": 2,
        },
        "portfolio_gate_tolerances": {
            "return_tolerance": 0.01,
            "sharpe_tolerance": 0.05,
            "drawdown_tolerance": 0.02,
        },
        "curve_count": 45,
        "trading_days": 252,
    }


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _canonical(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def _canonical_sha256(value: Any) -> str:
    return hashlib.sha256(_canonical(value)).hexdigest()


def _write_immutable(path: Path, raw: bytes) -> None:
    path = Path(path)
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
        f"{hashlib.sha256(raw).hexdigest()}  {path.name}\n",
        encoding="ascii",
    )


def verify_sidecar(path: Path) -> str:
    path = Path(path)
    sidecar = path.with_name(path.name + ".sha256")
    if not path.is_file() or not sidecar.is_file():
        raise FileNotFoundError(path)
    parts = sidecar.read_text(encoding="ascii").strip().split()
    if len(parts) != 2 or parts[1] != path.name or parts[0] != sha256(path):
        raise RuntimeError(f"invalid sidecar: {path}")
    return parts[0]


def _tree_hashes(
    root: Path,
    windows: Mapping[str, tuple[date, date]],
) -> dict[str, dict[str, Any]]:
    root = Path(root)
    full_digest = hashlib.sha256()
    window_digests = {key: hashlib.sha256() for key in windows}
    window_counts = {key: 0 for key in windows}
    all_paths: list[Path] = []
    for path in sorted(root.glob("date=*/part.parquet")):
        label = path.parent.name.removeprefix("date=")
        try:
            day = date.fromisoformat(label)
        except ValueError:
            continue
        all_paths.append(path)
        relative = path.relative_to(root).as_posix().encode()
        full_digest.update(relative)
        full_digest.update(b"\0")
        with path.open("rb") as stream:
            while chunk := stream.read(1024 * 1024):
                full_digest.update(chunk)
        full_digest.update(b"\0")
        for key, (start, end) in windows.items():
            if start <= day <= end:
                window_digests[key].update(relative)
                window_digests[key].update(b"\0")
                with path.open("rb") as stream:
                    while chunk := stream.read(1024 * 1024):
                        window_digests[key].update(chunk)
                window_digests[key].update(b"\0")
                window_counts[key] += 1
    if not all_paths:
        raise FileNotFoundError(root)
    output = {
        "full": {
            "sha256": full_digest.hexdigest(),
            "partition_count": len(all_paths),
        }
    }
    for key, (start, end) in windows.items():
        if window_counts[key] == 0:
            raise FileNotFoundError(f"{root}: no partitions for {key}")
        output[key] = {
            "sha256": window_digests[key].hexdigest(),
            "partition_count": window_counts[key],
            "start": str(start),
            "end": str(end),
        }
    return output


def _compound(values: Iterable[float]) -> float:
    result = 1.0
    for value in values:
        result *= 1.0 + float(value)
    return result - 1.0


def _curve_returns(curve: Sequence[Mapping[str, Any]]) -> dict[str, float]:
    output: dict[str, float] = {}
    for index in range(1, len(curve)):
        previous = float(curve[index - 1]["value"])
        current = float(curve[index]["value"])
        if previous > 0.0 and math.isfinite(previous) and math.isfinite(current):
            output[str(curve[index]["date"])[:10]] = current / previous - 1.0
    return output


def _annualize(total_return: float, observations: int) -> float | None:
    if observations <= 0 or total_return <= -1.0:
        return None
    return (1.0 + total_return) ** (252.0 / observations) - 1.0


def _safe_ratio(numerator: float, denominator: float) -> float | None:
    if not math.isfinite(denominator) or abs(denominator) <= 1e-15:
        return None
    value = numerator / denominator
    return value if math.isfinite(value) else None


def _max_drawdown(returns: Sequence[float]) -> float | None:
    if not returns:
        return None
    equity = np.concatenate(([1.0], np.cumprod(1.0 + np.asarray(returns, dtype=np.float64))))
    peaks = np.maximum.accumulate(equity)
    drawdowns = equity / peaks - 1.0
    return float(np.min(drawdowns))


def _trade_reward_metrics(trades: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    pct_values: list[float] = []
    amount_values: list[float] = []
    for trade in trades:
        pct = trade.get("pnl_pct")
        amount = trade.get("pnl_amount")
        if isinstance(pct, (int, float)) and not isinstance(pct, bool):
            value = float(pct)
            if math.isfinite(value):
                pct_values.append(value)
        if isinstance(amount, (int, float)) and not isinstance(amount, bool):
            value = float(amount)
            if math.isfinite(value):
                amount_values.append(value)
    ratio_values = pct_values or amount_values
    wins = [value for value in ratio_values if value > 0.0]
    losses = [value for value in ratio_values if value < 0.0]
    avg_win = float(np.mean(wins)) if wins else None
    avg_loss = float(np.mean(losses)) if losses else None
    avg_win_loss_ratio = (
        _safe_ratio(avg_win, abs(avg_loss))
        if avg_win is not None and avg_loss is not None
        else None
    )
    amount_wins = [value for value in amount_values if value > 0.0]
    amount_losses = [value for value in amount_values if value < 0.0]
    gross_profit = sum(amount_wins)
    gross_loss = abs(sum(amount_losses))
    return {
        "trade_count": len(ratio_values),
        "win_count": len(wins),
        "loss_count": len(losses),
        "avg_win": round(avg_win, 10) if avg_win is not None else None,
        "avg_loss": round(avg_loss, 10) if avg_loss is not None else None,
        "avg_win_loss_ratio": round(avg_win_loss_ratio, 8) if avg_win_loss_ratio is not None else None,
        "profit_factor": round(_safe_ratio(gross_profit, gross_loss), 8) if gross_loss > 0 else None,
        "win_rate": round(len(wins) / len(ratio_values), 8) if ratio_values else None,
    }


def _aligned_series(
    curve: Sequence[Mapping[str, Any]],
    index_returns: Mapping[str, float],
    *,
    start: date,
    end: date,
) -> dict[str, Any]:
    strategy = _curve_returns(curve)
    start_text = str(start)
    end_text = str(end)
    days = [
        day
        for day in sorted(strategy)
        if start_text < day <= end_text and day in index_returns
    ]
    missing = [
        day
        for day in sorted(strategy)
        if start_text < day <= end_text and day not in index_returns
    ]
    if missing:
        raise RuntimeError(f"R651 strategy days missing HS300 returns: {missing[:3]}")
    if not days:
        raise RuntimeError(f"R651 empty aligned series: {start}..{end}")
    strategy_values = np.asarray([strategy[day] for day in days], dtype=np.float64)
    index_values = np.asarray([index_returns[day] for day in days], dtype=np.float64)
    benchmark_days = [
        day
        for day in sorted(index_returns)
        if start_text < day <= end_text
    ]
    return {
        "days": days,
        "strategy_returns": strategy,
        "strategy": strategy_values,
        "index": index_values,
        "excess": strategy_values - index_values,
        "benchmark_days": benchmark_days,
        "benchmark": np.asarray([index_returns[day] for day in benchmark_days], dtype=np.float64),
    }


def _performance_profile(
    curve: Sequence[Mapping[str, Any]],
    trades: Sequence[Mapping[str, Any]],
    index_returns: Mapping[str, float],
    *,
    start: date,
    end: date,
) -> dict[str, Any]:
    aligned = _aligned_series(curve, index_returns, start=start, end=end)
    strategy = aligned["strategy"]
    index = aligned["index"]
    excess = aligned["excess"]
    observations = len(aligned["days"])
    total_return = _compound(strategy.tolist())
    benchmark_return = _compound(aligned["benchmark"].tolist())
    cumulative_excess = total_return - benchmark_return
    annualized_return = _annualize(total_return, len(curve))
    annualized_excess = _annualize(cumulative_excess, observations)
    strategy_std = float(strategy.std(ddof=1)) if observations > 1 else 0.0
    excess_std = float(excess.std(ddof=1)) if observations > 1 else 0.0
    downside = np.minimum(strategy, 0.0)
    downside_deviation = float(np.sqrt(np.mean(np.square(downside)))) if observations else 0.0
    mean_strategy = float(strategy.mean())
    mean_excess = float(excess.mean())
    sharpe = (
        _safe_ratio(mean_strategy * math.sqrt(252.0), strategy_std)
        if strategy_std > 0.0
        else None
    )
    sortino = (
        _safe_ratio(mean_strategy * math.sqrt(252.0), downside_deviation)
        if downside_deviation > 0.0
        else None
    )
    excess_sharpe = (
        _safe_ratio(mean_excess * math.sqrt(252.0), excess_std)
        if excess_std > 0.0
        else None
    )
    tracking_error = excess_std * math.sqrt(252.0) if observations > 1 else None
    max_drawdown = _max_drawdown(strategy.tolist())
    calmar = (
        _safe_ratio(annualized_return, abs(max_drawdown))
        if annualized_return is not None and max_drawdown is not None and max_drawdown < 0.0
        else None
    )
    down_mask = index < 0.0
    up_mask = index > 0.0
    downside_capture = (
        _safe_ratio(float(strategy[down_mask].mean()), float(index[down_mask].mean()))
        if bool(np.any(down_mask))
        else None
    )
    upside_capture = (
        _safe_ratio(float(strategy[up_mask].mean()), float(index[up_mask].mean()))
        if bool(np.any(up_mask))
        else None
    )
    worst_index = int(np.argmin(strategy))
    trade_metrics = _trade_reward_metrics(trades)
    return {
        "observations": observations,
        "start": aligned["days"][0],
        "end": aligned["days"][-1],
        "total_return": round(total_return, 10),
        "annualized_return": round(annualized_return, 10) if annualized_return is not None else None,
        "benchmark_return": round(benchmark_return, 10),
        "cumulative_excess": round(cumulative_excess, 10),
        "annualized_excess": round(annualized_excess, 10) if annualized_excess is not None else None,
        "mean_daily_return": round(mean_strategy, 12),
        "mean_daily_excess": round(mean_excess, 12),
        "sharpe": round(sharpe, 8) if sharpe is not None else None,
        "excess_sharpe": round(excess_sharpe, 8) if excess_sharpe is not None else None,
        "sortino": round(sortino, 8) if sortino is not None else None,
        "calmar": round(calmar, 8) if calmar is not None else None,
        "max_drawdown": round(max_drawdown, 10) if max_drawdown is not None else None,
        "tracking_error": round(tracking_error, 10) if tracking_error is not None else None,
        "downside_capture": round(downside_capture, 8) if downside_capture is not None else None,
        "upside_capture": round(upside_capture, 8) if upside_capture is not None else None,
        "downside_capture_hs300": round(downside_capture, 8) if downside_capture is not None else None,
        "upside_capture_hs300": round(upside_capture, 8) if upside_capture is not None else None,
        **trade_metrics,
        "worst_day": {
            "date": aligned["days"][worst_index],
            "return": round(float(strategy[worst_index]), 10),
        },
    }


def _monthly_rows(
    curve: Sequence[Mapping[str, Any]],
    index_returns: Mapping[str, float],
    *,
    start: date,
    end: date,
) -> list[dict[str, Any]]:
    aligned = _aligned_series(curve, index_returns, start=start, end=end)
    strategy_returns = aligned["strategy_returns"]
    strategy_grouped: dict[str, list[str]] = {}
    benchmark_grouped: dict[str, list[str]] = {}
    for day in aligned["days"]:
        strategy_grouped.setdefault(day[:7], []).append(day)
    for day in aligned["benchmark_days"]:
        benchmark_grouped.setdefault(day[:7], []).append(day)
    rows: list[dict[str, Any]] = []
    for month in sorted(set(strategy_grouped) | set(benchmark_grouped)):
        strategy_days = strategy_grouped.get(month, [])
        benchmark_days = benchmark_grouped.get(month, [])
        if not strategy_days or not benchmark_days:
            continue
        strategy = _compound(strategy_returns[day] for day in strategy_days)
        benchmark = _compound(index_returns[day] for day in benchmark_days)
        rows.append(
            {
                "month": month,
                "observations": len(strategy_days),
                "first_date": strategy_days[0],
                "last_date": strategy_days[-1],
                "strategy_return": round(strategy, 10),
                "hs300_return": round(benchmark, 10),
                "excess": round(strategy - benchmark, 10),
            }
        )
    return rows


def _monthly_diagnostics(
    curve: Sequence[Mapping[str, Any]],
    index_returns: Mapping[str, float],
    *,
    start: date,
    end: date,
) -> dict[str, Any]:
    rows = _monthly_rows(curve, index_returns, start=start, end=end)
    positive = [row for row in rows if float(row["excess"]) > 0.0]
    negative = [row for row in rows if float(row["excess"]) < 0.0]
    positive_values = sorted((float(row["excess"]) for row in positive), reverse=True)
    positive_sum = sum(positive_values)
    if positive_sum > 0.0:
        top2_share = sum(positive_values[:2]) / positive_sum
        shares = [value / positive_sum for value in positive_values]
        hhi = sum(value * value for value in shares)
        normalized = (
            (hhi - 1.0 / len(rows)) / (1.0 - 1.0 / len(rows))
            if len(rows) > 1
            else None
        )
    else:
        top2_share = None
        hhi = None
        normalized = None
    best = max(rows, key=lambda row: float(row["excess"])) if rows else None
    worst = min(rows, key=lambda row: float(row["excess"])) if rows else None
    worst_strategy = min(rows, key=lambda row: float(row["strategy_return"])) if rows else None
    concentration_flag = (
        (top2_share is not None
        and top2_share >= 0.8)
        or (bool(rows) and len(positive) / len(rows) < 0.6)
    )
    return {
        "diagnostic_only": True,
        "veto": False,
        "months": len(rows),
        "positive_excess_months": len(positive),
        "negative_excess_months": len(negative),
        "positive_ratio": round(len(positive) / len(rows), 8) if rows else None,
        "top2_positive_share": round(float(top2_share), 8) if top2_share is not None else None,
        "hhi_positive": round(float(hhi), 8) if hhi is not None else None,
        "hhi_positive_normalized": round(float(normalized), 8) if normalized is not None else None,
        "best_excess_month": best,
        "worst_excess_month": worst,
        "worst_strategy_month": worst_strategy,
        "time_concentrated_diagnostic": concentration_flag,
        "rows": rows,
    }


def _relative_to_baseline(
    candidate: Mapping[str, Any], baseline: Mapping[str, Any]
) -> dict[str, float | None]:
    keys = (
        "annualized_return",
        "annualized_excess",
        "excess_sharpe",
        "sortino",
        "calmar",
        "avg_win_loss_ratio",
        "profit_factor",
        "max_drawdown",
    )
    output: dict[str, float | None] = {}
    for key in keys:
        left = candidate.get(key)
        right = baseline.get(key)
        if isinstance(left, (int, float)) and not isinstance(left, bool) and isinstance(right, (int, float)) and not isinstance(right, bool):
            output[key] = round(float(left) - float(right), 10)
        else:
            output[key] = None
    return output


# ---------------------------------------------------------------------------
# 冻结源结果、manifest 与输入绑定
# ---------------------------------------------------------------------------


@cache
def _load_module(name: str) -> Any:
    path = _project_root() / "scripts" / f"{name}.py"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _source_paths() -> dict[str, dict[str, Path]]:
    paths = _paths()
    return {
        "r630": {
            "result": paths["r630_result"],
            "prereg": paths["r630_prereg"],
            "runner": paths["r630_runner"],
        },
        "r644": {
            "result": paths["r644_result"],
            "prereg": paths["r644_prereg"],
            "runner": paths["r644_runner"],
        },
        "r645": {
            "result": paths["r645_result"],
            "prereg": paths["r645_prereg"],
            "runner": paths["r645_runner"],
        },
        "r646": {
            "result": paths["r646_result"],
            "prereg": paths["r646_prereg"],
            "runner": paths["r646_runner"],
        },
        "r647": {
            "result": paths["r647_result"],
            "prereg": paths["r647_prereg"],
            "runner": paths["r647_runner"],
        },
        "r648b": {
            "result": paths["r648b_result"],
            "prereg": paths["r648b_prereg"],
            "runner": paths["r648b_runner"],
        },
    }


def _source_rows(results: Mapping[str, Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    constants = _constants()
    rows: dict[str, dict[str, Any]] = {}
    for candidate, spec in constants["candidates"].items():
        result = results[spec["source"]]
        source_variant = str(spec["source_variant"])
        variant_group = result["metrics"]["variants"][source_variant]
        for window, costs in constants["costs"].items():
            for cost in costs:
                variant = variant_group[window][cost]
                manifests = [
                    row
                    for row in result["metrics"].get("run_manifests", [])
                    if row.get("variant") == source_variant
                    and row.get("window") == window
                    and row.get("cost") == cost
                ]
                if len(manifests) != 1:
                    raise RuntimeError(
                        f"R651 source manifest row missing: "
                        f"{candidate}|{window}|{cost}"
                    )
                manifest = manifests[0]
                curve_sha = (
                    (variant.get("metrics") or {})
                    .get("comparison", {})
                    .get("curve_sha256")
                )
                if not isinstance(curve_sha, str):
                    raise RuntimeError(
                        f"R651 source curve hash missing: {candidate}|{window}|{cost}"
                    )
                rows[f"{candidate}|{window}|{cost}"] = {
                    "candidate": candidate,
                    "source": spec["source"],
                    "source_variant": source_variant,
                    "window": window,
                    "cost": cost,
                    "run_id": str(variant["run_id"]),
                    "manifest_path": str(manifest["manifest_path"]),
                    "manifest_sha256": str(manifest["manifest_sha256"]),
                    "curve_sha256": curve_sha,
                    "stats": dict(variant.get("stats") or {}),
                    "trade_count": variant.get("trade_count"),
                    "start": str(variant.get("start")),
                    "end": str(variant.get("end")),
                    "metrics": dict(variant.get("metrics") or {}),
                }
    expected = sum(len(costs) for costs in constants["costs"].values()) * len(
        constants["candidates"]
    )
    if len(rows) != expected or expected != constants["curve_count"]:
        raise RuntimeError(f"R651 expected {expected} source rows, got {len(rows)}")
    return rows


@cache
def _load_source() -> dict[str, Any]:
    paths = _source_paths()
    constants = _constants()
    actual_hashes: dict[str, str] = {}
    results: dict[str, dict[str, Any]] = {}
    for key, item in paths.items():
        result_hash = verify_sidecar(item["result"])
        expected = constants["expected_source_hashes"][key]
        if result_hash != expected:
            raise RuntimeError(f"R651 source result hash mismatch: {key}")
        prereg_hash = verify_sidecar(item["prereg"])
        runner_hash = sha256(item["runner"])
        result = json.loads(item["result"].read_text(encoding="utf-8"))
        if result.get("preregistration_sha256") != prereg_hash:
            raise RuntimeError(f"R651 source preregistration hash mismatch: {key}")
        if result.get("runner_sha256") != runner_hash:
            raise RuntimeError(f"R651 source runner hash mismatch: {key}")
        actual_hashes[f"{key}_result_sha256"] = result_hash
        actual_hashes[f"{key}_preregistration_sha256"] = prereg_hash
        actual_hashes[f"{key}_runner_sha256"] = runner_hash
        results[key] = result

    expected_ids = {
        "r630": "R630",
        "r644": "R644",
        "r645": "R645",
        "r646": "R646",
        "r647": "R647",
        "r648b": "R648B",
    }
    for key, research_id in expected_ids.items():
        if results[key].get("research_id") != research_id:
            raise RuntimeError(f"R651 source research_id mismatch: {key}")

    manifest_hashes: dict[str, str] = {}
    manifest_counts: dict[str, int] = {}
    data_dir = _paths()["data"]
    for key, result in results.items():
        rows = result["metrics"].get("run_manifests") or []
        manifest_counts[key] = len(rows)
        for row in rows:
            manifest_path = data_dir / str(row["manifest_path"])
            digest = sha256(manifest_path)
            if digest != row["manifest_sha256"]:
                raise RuntimeError(f"R651 manifest hash mismatch: {key}|{row['run_id']}")
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            if manifest.get("run_id") != row["run_id"]:
                raise RuntimeError(f"R651 manifest run_id mismatch: {key}|{row['run_id']}")
            label = (
                f"{key}_{row['variant']}_{row['window']}_{row['cost']}"
                .replace("|", "_")
            )
            manifest_hashes[f"{label}_manifest_sha256"] = digest

    for key in ("r646", "r647"):
        used = (
            results[key].get("metrics", {})
            .get("source_consistency", {})
            .get("used_manifests", {})
        )
        manifest_counts[key] = len(used)
        for label, row in used.items():
            manifest_path = data_dir / str(row["path"])
            digest = sha256(manifest_path)
            if digest != row["sha256"]:
                raise RuntimeError(f"R651 used-manifest hash mismatch: {key}|{label}")
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            if manifest.get("run_id") != row["run_id"]:
                raise RuntimeError(f"R651 used-manifest run_id mismatch: {key}|{label}")
            safe = str(label).replace("|", "_").replace("/", "_")
            manifest_hashes[f"{key}_{safe}_manifest_sha256"] = digest

    rows = _source_rows(results)
    for key, row in rows.items():
        manifest_path = data_dir / row["manifest_path"]
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        summary = manifest.get("result_summary") or {}
        expected = row.get("stats") or {}
        for field in ("total_return", "annual_return", "max_drawdown", "sharpe", "n_trades"):
            if field not in summary:
                raise RuntimeError(f"R651 manifest summary missing {field}: {key}")
            tolerance = 5e-3 if field == "sharpe" else 1e-4
            if abs(float(summary[field]) - float(expected.get(field) or 0.0)) > tolerance:
                raise RuntimeError(f"R651 manifest summary mismatch: {key}|{field}")
    return {
        "results": results,
        "rows": rows,
        "hashes": actual_hashes,
        "manifest_hashes": manifest_hashes,
        "manifest_counts": manifest_counts,
        "prepared_matrix_binding_sha256": _canonical_sha256(
            results["r645"]["metrics"]["prepared_matrix_binding"]
        ),
        "score_binding_sha256": _canonical_sha256(
            results["r645"]["metrics"]["score_binding"]
        ),
        "r648b_prepared_matrix_binding_sha256": _canonical_sha256(
            results["r648b"]["metrics"]["prepared_matrix_binding"]
        ),
        "r648b_score_binding_sha256": _canonical_sha256(
            results["r648b"]["metrics"]["score_binding"]
        ),
    }


def _runtime_code_binding() -> dict[str, Any]:
    root = _project_root()
    files = [
        "backend/app/backtest/engine.py",
        "backend/app/backtest/strategy.py",
        "backend/app/backtest/matrix.py",
        "backend/app/strategy/engine.py",
        "backend/app/strategy/scoring.py",
        "backend/app/factor_research/incremental.py",
        "backend/app/factor_research/sets.py",
        "backend/app/factor_research/models.py",
        "backend/app/factor_research/scoring_adapter.py",
        "backend/app/factor_research/research_contract.py",
        "backend/app/factor_research/automation.py",
        "backend/app/factor_research/ledger.py",
        "backend/app/factor_research/locking.py",
        "scripts/research_r630_fixed_current_universe_evaluation.py",
        "scripts/research_r644_bk6_confirmation.py",
        "scripts/research_r645_ep_injection_boundary.py",
        "scripts/research_r646_bk6_subperiod_robustness.py",
        "scripts/research_r647_k6w15_subperiod_robustness.py",
        "scripts/research_r648b_value_factor_generalization.py",
        "scripts/research_r651_ep_risk_reward_library.py",
    ]
    hashes = {path: sha256(root / path) for path in files}
    return {
        "code_sha256": _canonical_sha256(hashes),
        "files": hashes,
    }


def _catalog_inputs() -> dict[str, Any]:
    data_dir = _paths()["data"]
    latest = load_latest_catalog(data_dir)
    if latest is None:
        raise FileNotFoundError("factor catalog latest snapshot missing")
    snapshot_path = (
        data_dir
        / "factor_research"
        / "catalog"
        / "snapshots"
        / f"{latest.snapshot_id.removeprefix('sha256:')}.json"
    )
    if not snapshot_path.is_file():
        raise FileNotFoundError(snapshot_path)
    snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
    factor_ids = {
        item.get("factor_id")
        for item in snapshot.get("factors", [])
        if isinstance(item, Mapping)
    }
    if _constants()["factor_set"]["factor_id"] not in factor_ids:
        raise RuntimeError("EP factor missing from latest catalog snapshot")
    return {
        "latest": latest,
        "snapshot_path": snapshot_path,
        "snapshot": snapshot,
    }


def _factor_set_input_hashes() -> dict[str, str]:
    paths = _paths()
    catalog = _catalog_inputs()
    items = {
        "catalog_latest_json_sha256": sha256(paths["data"] / "factor_research" / "catalog" / "latest.json"),
        "catalog_snapshot_sha256": sha256(catalog["snapshot_path"]),
        "ep_definition_sha256": sha256(paths["ep_definition"]),
        "cash_quality_definition_sha256": sha256(paths["cash_quality_definition"]),
        "field_taxonomy_sha256": sha256(paths["field_taxonomy"]) if paths["field_taxonomy"].is_file() else hashlib.sha256(b"").hexdigest(),
        "historical_aliases_sha256": sha256(paths["historical_aliases"]) if paths["historical_aliases"].is_file() else hashlib.sha256(b"").hexdigest(),
        "core_v1_head_sha256": sha256(paths["core_v1_head"]),
        "core_v1_version_2_sha256": sha256(paths["core_v1_version"]),
    }
    items["factor_set_inputs_sha256"] = _canonical_sha256(items)
    return items


@lru_cache(maxsize=1)
def _input_hashes() -> dict[str, str]:
    constants = _constants()
    source = _load_source()
    hashes: dict[str, str] = dict(source["hashes"])
    hashes.update(source["manifest_hashes"])
    for key, row in source["rows"].items():
        safe = key.replace("|", "_")
        hashes[f"{safe}_manifest_sha256"] = row["manifest_sha256"]
        hashes[f"{safe}_curve_sha256"] = row["curve_sha256"]
    hashes["r645_prepared_matrix_binding_sha256"] = source["prepared_matrix_binding_sha256"]
    hashes["r645_score_binding_sha256"] = source["score_binding_sha256"]
    hashes["r648b_prepared_matrix_binding_sha256"] = source["r648b_prepared_matrix_binding_sha256"]
    hashes["r648b_score_binding_sha256"] = source["r648b_score_binding_sha256"]

    windows = constants["windows"]
    paths = _paths()
    for label, root in (
        ("kline_daily_enriched", paths["kline"]),
        ("hs300_index_daily", paths["index_daily"]),
        ("hs300_index_enriched", paths["index_enriched"]),
    ):
        tree = _tree_hashes(root, windows)
        hashes[f"{label}_full_sha256"] = tree["full"]["sha256"]
        for window, item in tree.items():
            if window == "full":
                continue
            hashes[f"{label}_window_{window}_sha256"] = item["sha256"]
    hashes["industry_history_sha256"] = sha256(paths["industry"])

    runtime = _runtime_code_binding()
    hashes["runtime_code_sha256"] = runtime["code_sha256"]
    for path, digest in runtime["files"].items():
        key = "runtime_" + path.replace("/", "_").replace(".", "_")
        hashes[key] = digest
    hashes.update(_factor_set_input_hashes())
    return dict(sorted(hashes.items()))


# ---------------------------------------------------------------------------
# 预注册设计与合同声明
# ---------------------------------------------------------------------------


def _output_policy() -> dict[str, Any]:
    return {
        "active_version": None,
        "orders_generated": False,
        "paper_target_generated": False,
        "production_enabled": False,
    }


def _standard_validation_declaration() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "suite_version": "v1",
        "gbm": {
            "required": False,
            "status": "not_applicable",
            "reason": "R651 仅读取冻结结果重建曲线做风险收益归因，不产生合成市场压力结论。",
        },
        "parameter_mc": {
            "required": False,
            "status": "not_applicable",
            "reason": "候选、窗口、成本与指标均已冻结，无参数搜索或选参。",
        },
        "artifacts": [],
    }


def _known_limits() -> list[str]:
    return [
        "R651 是 attribution，不是 project_formal、策略准入、前向 OOS 或生产可用证明。",
        "曲线来自冻结 manifest/config 与 prepared matrix 的确定性内存重建；不调用 run_with_evidence，不写新 backtest manifest/run_id。",
        "R630/R644/R645/R648B 使用固定当前 HS300 成分池，存在幸存者偏差；train/validation/recent 均来自同一历史样本。",
        "月度正超额比例、最差月与 time_concentrated 仅作诊断，不单独否决候选。",
        "portfolio_gate 仅按 incremental.portfolio_gate 既有默认容差作诊断，不是新硬门禁。",
        "5x 成本仅作压力披露，不作为硬否决。",
        "cash_quality 的 validation 未过 R648B -2% 噪声底线，不能因同机制标签而视为泛化成功。",
        "不产生 active_version、订单、纸面目标、网络采集、定时任务或生产启用。",
    ]


def _design() -> dict[str, Any]:
    constants = _constants()
    source = _load_source()
    prepared_matrix = source["results"]["r645"]["metrics"]["prepared_matrix_binding"]
    return {
        "question": "在用户修正后的风险收益口径下，K6/w1.5、B_K6、static13/conditional_equal 与 cash_quality 同机制候选，谁在成本后收益、风险补偿、盈亏比和组合增量上更值得进入 research-only 因子库？",
        "hypothesis": "若 K6/w1.5 的高收益不是以不可接受的风险补偿缺失为代价，则它应同时具备较高的成本后年化超额、excess Sharpe、Calmar、平均盈亏比与 profit factor；月度正负和 time_concentrated 只解释收益分布，不单独否决。",
        "method": "读取 R630/R644/R645/R648B 冻结结果及 manifest，按冻结 config 与 prepared matrix 在内存中确定性重建 5 candidates × 9 window/cost = 45 条曲线；逐条核对 curve_sha256 与 manifest SHA-256，再计算统一风险收益画像、相对 static13 增量与 portfolio_gate 诊断。",
        "windows": {
            key: {"start": str(value[0]), "end": str(value[1])}
            for key, value in constants["windows"].items()
        },
        "costs": {key: list(values) for key, values in constants["costs"].items()},
        "candidate_mapping": {
            key: {
                "label": spec["label"],
                "source": spec["source"].upper(),
                "source_variant": spec["source_variant"],
                "score_field": spec["score_field"],
            }
            for key, spec in constants["candidates"].items()
        },
        "primary_candidate": constants["primary_candidate"],
        "baseline_candidate": constants["baseline_candidate"],
        "metric_definitions": {
            "annualized_return": "冻结窗口内日收益复利后按 252/observations 年化。",
            "annualized_excess": "策略与 HS300 同窗复利收益之差，再按 252/observations 年化。",
            "cumulative_excess": "策略复利收益减同窗 HS300 复利收益。",
            "sharpe": "日收益均值 / 日收益样本标准差 × sqrt(252)。",
            "excess_sharpe": "日超额均值 / 日超额样本标准差 × sqrt(252)。",
            "sortino": "日收益均值 / 下行偏差 × sqrt(252)。",
            "calmar": "年化绝对收益 / abs(max_drawdown)。",
            "max_drawdown": "窗口内权益相对历史峰值的最大回撤。",
            "avg_win_loss_ratio": "盈利交易平均 pnl_amount / abs(亏损交易平均 pnl_amount)。",
            "profit_factor": "标准 profit factor：盈利交易 pnl_amount 总和 / abs(亏损交易 pnl_amount 总和)。",
            "win_rate": "盈利交易数 / 有效交易数。",
            "engine_profit_factor_alias": "现有冻结 stats 的 profit_factor 实为平均盈利/平均亏损；R651 将其对账到 avg_win_loss_ratio，并另报标准 profit_factor。",
            "downside_capture_hs300": "HS300 下跌日策略平均收益 / HS300 下跌日平均收益。",
            "upside_capture_hs300": "HS300 上涨日策略平均收益 / HS300 上涨日平均收益。",
            "tracking_error": "日超额样本标准差 × sqrt(252)。",
            "worst_day": "窗口内最差策略日收益（只披露）。",
            "worst_month": "窗口内最差策略月收益与最差超额月（只披露）。",
        },
        "diagnostic_policy": {
            "monthly_positive_ratio": "诊断，不否决。",
            "worst_month": "诊断，不否决。",
            "time_concentrated": "诊断，不否决；沿用月度正超额集中度定义。",
            "portfolio_gate": "调用 incremental.portfolio_gate 既有默认容差作组合增量诊断，不作为新硬门禁。",
            "costs": "2x/3x 主评价，5x 仅 full 压力披露。",
        },
        "portfolio_gate": constants["portfolio_gate_tolerances"],
        "prepared_matrix_binding": {
            "windows": prepared_matrix,
            "r645_score_binding_sha256": source["score_binding_sha256"],
            "r648b_score_binding_sha256": source["r648b_score_binding_sha256"],
        },
        "runtime_code_binding": _runtime_code_binding(),
        "factor_library_registration": {
            **constants["factor_set"],
            "membership_status": "watch",
            "research_only": True,
            "active_version": None,
            "gate_location": "strategy-layer rule, not a static factor weight",
            "weight_semantics": "research overlay weight 1.5; not a normalized active portfolio",
            "excluded_from_active": ["uf_cash_quality", "log_amount"],
        },
        "standard_validation": _standard_validation_declaration(),
    }


def _gates() -> dict[str, Any]:
    constants = _constants()
    source = _load_source()
    return {
        "source_hashes_verified": True,
        "curve_reconstruction_required": True,
        "expected_curve_count": constants["curve_count"],
        "expected_candidate_count": len(constants["candidates"]),
        "manifest_counts": source["manifest_counts"],
        "manifest_counts_unchanged": True,
        "monthly_diagnostic_only": True,
        "time_concentration_diagnostic_only": True,
        "portfolio_gate_diagnostic_only": True,
        "research_only": True,
        "active_version": None,
        "known_limits": _known_limits(),
    }


def _falsification_checks() -> list[str]:
    return [
        "45/45 重建曲线的 canonical SHA-256 与冻结 result curve_sha256 完全一致",
        "R630/R644/R645/R646/R647/R648B 源结果、预注册、runner 与全部 run_manifests 文件哈希均核对",
        "运行前后 backtest manifest 数量不变，没有新增 run_id",
        "每个窗口/cost 的复利收益、MDD、Sharpe 与源 stats 在容差内一致",
        "EP K6/w1.5 的高收益与风险补偿同时展示，不用单一比率替代完整画像",
        "monthly_positive_ratio、worst_month 与 time_concentrated 仅进入诊断，不参与否决",
        "portfolio_gate 只报告既有 return/sharpe/drawdown 容差检查，不另造硬门禁",
        "研究因子集只建立 watch/research-only 版本，active_version 保持 null",
        "cash_quality 与 log_amount 不进入新集合 active，cash_quality 泛化失败如实披露",
    ]


def freeze_preregistration(root: Path | None = None) -> Path:
    paths = _paths()
    if paths["prereg"].exists() or paths["prereg"].with_name(
        paths["prereg"].name + ".sha256"
    ).exists():
        raise FileExistsError(paths["prereg"])
    design = _design()
    payload = {
        "schema_version": 1,
        "research_id": _constants()["research_id"],
        "research_type": RESEARCH_TYPE,
        "question": design["question"],
        "hypothesis": design["hypothesis"],
        "study_scope": "research_only",
        "runner": _constants()["runner"],
        "runner_sha256": sha256(Path(__file__).resolve()),
        "data_source": "project_historical_frozen_r630_r644_r645_r648b",
        "input_hashes": _input_hashes(),
        "parameters": design,
        "sample": {
            "windows": design["windows"],
            "benchmark": _constants()["benchmark"],
            "universe": "fixed current HS300 constituents (283 symbols)",
            "data_cutoff": "2026-11-05",
            "source_results": [
                "data/factor_research/research/r630_fixed_current_universe_evaluation_result.json",
                "data/factor_research/research/r644_bk6_confirmation_result.json",
                "data/factor_research/research/r645_ep_injection_boundary_result.json",
                "data/factor_research/research/r646_bk6_subperiod_robustness_result.json",
                "data/factor_research/research/r647_k6w15_subperiod_robustness_result.json",
                "data/factor_research/research/r648b_value_factor_generalization_result.json",
            ],
        },
        "execution": {
            "matching": "open_t+1",
            "cost_multiplier": 2.0,
            "cost_stress_multiplier": 3.0,
            "cost_warning_multiplier": 5.0,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "gates": _gates(),
        "falsification_checks": _falsification_checks(),
        "output_policy": _output_policy(),
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    ResearchPreregistration.model_validate(payload)
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    _write_immutable(paths["prereg"], raw)
    return paths["prereg"]


def _verify_binding() -> dict[str, Any]:
    paths = _paths()
    prereg_hash = verify_sidecar(paths["prereg"])
    prereg = json.loads(paths["prereg"].read_text(encoding="utf-8"))
    if prereg["runner_sha256"] != sha256(Path(__file__).resolve()):
        raise RuntimeError("R651 runner hash no longer matches preregistration")
    current_hashes = _input_hashes()
    if prereg["input_hashes"] != current_hashes:
        missing = sorted(set(prereg["input_hashes"]) - set(current_hashes))
        extra = sorted(set(current_hashes) - set(prereg["input_hashes"]))
        changed = sorted(
            key
            for key in set(prereg["input_hashes"]) & set(current_hashes)
            if prereg["input_hashes"][key] != current_hashes[key]
        )
        raise RuntimeError(
            f"R651 input changed: missing={missing} extra={extra} changed={changed}"
        )
    if prereg["parameters"] != _design():
        raise RuntimeError("R651 design changed after freeze")
    return {
        "preregistration_sha256": prereg_hash,
        "prereg": prereg,
        "source": _load_source(),
        "input_hashes": current_hashes,
    }


# ---------------------------------------------------------------------------
# 冻结曲线确定性重建
# ---------------------------------------------------------------------------


@lru_cache(maxsize=1)
def _load_prepared_r645() -> dict[str, Any]:
    module = _load_module("research_r645_ep_injection_boundary")
    prepared = module._load_fixed_panel_and_prepared(_project_root())
    source = _load_source()
    if _canonical_sha256(prepared["prepared_matrix"]) != source["prepared_matrix_binding_sha256"]:
        raise RuntimeError("R651 R645 prepared matrix binding changed")
    if _canonical_sha256(prepared["score_binding"]) != source["score_binding_sha256"]:
        raise RuntimeError("R651 R645 score binding changed")
    return prepared


@lru_cache(maxsize=1)
def _load_prepared_r648b() -> dict[str, Any]:
    module = _load_module("research_r648b_value_factor_generalization")
    prepared = module._load_fixed_panel_and_prepared(_project_root())
    source = _load_source()
    if _canonical_sha256(prepared["prepared_matrix"]) != source["r648b_prepared_matrix_binding_sha256"]:
        raise RuntimeError("R651 R648B prepared matrix binding changed")
    if _canonical_sha256(prepared["score_binding"]) != source["r648b_score_binding_sha256"]:
        raise RuntimeError("R651 R648B score binding changed")
    return prepared


def _index_returns(service: Any) -> dict[str, float]:
    constants = _constants()
    start, end = constants["windows"]["full"]
    frame = service.engine.repo.get_index_daily(
        constants["benchmark"],
        start,
        end,
        columns=["date", "close"],
    )
    import polars as pl

    frame = frame.filter(
        pl.col("close").is_not_null() & (pl.col("close") > 0)
    ).sort("date")
    dates = [str(value)[:10] for value in frame["date"].to_list()]
    closes = [float(value) for value in frame["close"].to_list()]
    if len(dates) < 1000:
        raise RuntimeError("R651 HS300 index series too short")
    return {
        dates[index]: closes[index] / closes[index - 1] - 1.0
        for index in range(1, len(dates))
    }


def _replay_curve(
    prepared: Mapping[str, Any],
    *,
    candidate: str,
    window: str,
    cost: str,
) -> dict[str, Any]:
    constants = _constants()
    spec = constants["candidates"][candidate]
    r533 = _load_module("research_r533_core_formal_portfolio")
    start, end = constants["windows"][window]
    prepared_window = prepared["prepared_by_window"][window]
    service = prepared["service"]
    p5 = prepared["p5"]
    config = r533.build_formal_config(
        p5,
        prepared_window,
        start=start,
        end=end,
        max_positions=10,
        max_hold_days=60,
        cost_label=cost,
        score_field=spec["score_field"],
    )
    config.overrides = {
        **(config.overrides or {}),
        "stop_loss": -0.12,
        "trailing_stop": None,
    }
    config.params = {
        **(config.params or {}),
        "industry_by_symbol": prepared["runtime_fixed"]["industries"],
        "max_industry_positions": 3,
    }
    config.max_exposure_pct = 1.0
    config.position_sizing = "equal"
    config.position_policy = None
    config.position_policy_params = None
    if prepared_window.signature != service._matrix_prepare_signature(config):
        raise RuntimeError(f"R651 prepared signature mismatch: {candidate}|{window}|{cost}")
    from app.backtest.strategy import BacktestResultPolicy

    result = service.run(
        config,
        prepared=prepared_window,
        result_policy=BacktestResultPolicy(include_monte_carlo=False),
    )
    if result.error:
        raise RuntimeError(
            f"R651 replay error {candidate}|{window}|{cost}: {result.error}"
        )
    curve = list(result.equity_curve)
    trades = [dict(trade) for trade in result.trades]
    stats = dict(result.stats)
    return {
        "candidate": candidate,
        "window": window,
        "cost": cost,
        "curve": curve,
        "trades": trades,
        "stats": stats,
        "curve_points": len(curve),
        "reconstructed_curve_sha256": hashlib.sha256(_canonical(curve)).hexdigest(),
    }


def _stats_match(actual: Mapping[str, Any], expected: Mapping[str, Any]) -> bool:
    for field in ("total_return", "annual_return", "max_drawdown", "sharpe", "n_trades"):
        left = float(actual.get(field) or 0.0)
        right = float(expected.get(field) or 0.0)
        tolerance = 5e-3 if field == "sharpe" else 1e-4
        if abs(left - right) > tolerance:
            return False
    return True


def _recover_curves(source: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    prepared = {
        "r645": _load_prepared_r645(),
        "r648b": _load_prepared_r648b(),
    }
    output: dict[str, dict[str, Any]] = {}
    checkpoint = Path("/tmp/r651_curve_recovery.jsonl")
    if checkpoint.exists():
        checkpoint.unlink()
    for key, row in source["rows"].items():
        spec = _constants()["candidates"][row["candidate"]]
        prepared_key = spec["prepared"]
        print(f"R651: replay {key}", flush=True)
        run = _replay_curve(
            prepared[prepared_key],
            candidate=row["candidate"],
            window=row["window"],
            cost=row["cost"],
        )
        if run["reconstructed_curve_sha256"] != row["curve_sha256"]:
            raise RuntimeError(
                "R651 curve hash mismatch "
                f"{key}: {run['reconstructed_curve_sha256']} != {row['curve_sha256']}"
            )
        if not _stats_match(run["stats"], row["stats"]):
            raise RuntimeError(f"R651 replayed stats mismatch: {key}")
        run.update(
            {
                "source": row["source"],
                "source_variant": row["source_variant"],
                "run_id": row["run_id"],
                "manifest_path": row["manifest_path"],
                "expected_manifest_sha256": row["manifest_sha256"],
                "expected_curve_sha256": row["curve_sha256"],
            }
        )
        output[key] = run
        with checkpoint.open("a", encoding="utf-8") as stream:
            stream.write(
                json.dumps(
                    {
                        "key": key,
                        "run_id": row["run_id"],
                        "curve_sha256": run["reconstructed_curve_sha256"],
                        "curve_points": run["curve_points"],
                        "trade_count": len(run["trades"]),
                    },
                    ensure_ascii=False,
                    sort_keys=True,
                )
                + "\n"
            )
    if len(output) != _constants()["curve_count"]:
        raise RuntimeError(f"R651 replay count changed: {len(output)}")
    return output


# ---------------------------------------------------------------------------
# 风险收益画像与组合增量诊断
# ---------------------------------------------------------------------------


def _source_stats_checks(
    profile: Mapping[str, Any],
    source_stats: Mapping[str, Any],
    source_metrics: Mapping[str, Any] | None = None,
) -> dict[str, bool]:
    checks: dict[str, bool] = {}
    for field, profile_key, tolerance in (
        ("total_return", "total_return", 2e-4),
        ("annual_return", "annualized_return", 2e-4),
        ("max_drawdown", "max_drawdown", 2e-4),
        ("sharpe", "sharpe", 6e-3),
        ("n_trades", "trade_count", 0.0),
        # Existing engine stats name avg-win/avg-loss as profit_factor; R651
        # publishes that as avg_win_loss_ratio and keeps gross-profit/
        # gross-loss as the separate standard profit_factor.
        ("profit_factor", "avg_win_loss_ratio", 6e-3),
        ("win_rate", "win_rate", 6e-3),
    ):
        actual = profile.get(profile_key)
        expected = source_stats.get(field)
        if actual is None or expected is None:
            checks[field] = False
            continue
        checks[field] = abs(float(actual) - float(expected)) <= tolerance
    if source_metrics is not None:
        comparison = source_metrics.get("comparison") or {}
        cumulative = comparison.get("excess_hs300")
        annualized = source_metrics.get("excess_hs300_annual")
        checks["cumulative_relative"] = (
            isinstance(cumulative, (int, float))
            and abs(float(profile["cumulative_excess"]) - float(cumulative)) <= 2e-4
        )
        checks["annualized_relative"] = (
            isinstance(annualized, (int, float))
            and abs(float(profile["annualized_excess"]) - float(annualized)) <= 2e-4
        )
    return checks


def _analyze_runs(
    runs: Mapping[str, Mapping[str, Any]],
    source: Mapping[str, Any],
    index_returns: Mapping[str, float],
) -> dict[str, Any]:
    constants = _constants()
    profiles: dict[str, dict[str, dict[str, Any]]] = {}
    monthly: dict[str, dict[str, Any]] = {}
    source_checks: dict[str, dict[str, Any]] = {}
    for key, run in runs.items():
        candidate = str(run["candidate"])
        window = str(run["window"])
        cost = str(run["cost"])
        start, end = constants["windows"][window]
        profile = _performance_profile(
            run["curve"],
            run["trades"],
            index_returns,
            start=start,
            end=end,
        )
        checks = _source_stats_checks(
            profile,
            source["rows"][key]["stats"],
            source["rows"][key]["metrics"],
        )
        if not all(
            checks[field]
            for field in (
                "total_return",
                "annual_return",
                "max_drawdown",
                "sharpe",
                "n_trades",
                "cumulative_relative",
                "annualized_relative",
            )
        ):
            raise RuntimeError(f"R651 curve/source stats mismatch: {key}: {checks}")
        profiles.setdefault(candidate, {}).setdefault(window, {})[cost] = profile
        source_checks[key] = checks
        if cost == "2x":
            monthly.setdefault(candidate, {})[window] = _monthly_diagnostics(
                run["curve"],
                index_returns,
                start=start,
                end=end,
            )

    baseline = constants["baseline_candidate"]
    relative: dict[str, dict[str, dict[str, Any]]] = {}
    for candidate, windows in profiles.items():
        if candidate == baseline:
            continue
        relative[candidate] = {}
        for window, costs in windows.items():
            relative[candidate][window] = {}
            for cost, profile in costs.items():
                relative[candidate][window][cost] = _relative_to_baseline(
                    profile,
                    profiles[baseline][window][cost],
                )

    def gate_input(candidate: str) -> dict[str, dict[str, float]]:
        output: dict[str, dict[str, float]] = {}
        for group, window, cost in (
            ("full_2x", "full", "2x"),
            ("recent_2x", "recent", "2x"),
            ("full_3x", "full", "3x"),
        ):
            profile = profiles[candidate][window][cost]
            output[group] = {
                "annual_return": float(profile["annualized_return"]),
                "total_return": float(profile["total_return"]),
                "sharpe": float(profile["sharpe"]),
                "max_drawdown": float(profile["max_drawdown"]),
            }
        return output

    baseline_gate = gate_input(baseline)
    gate_diagnostics: dict[str, Any] = {}
    tolerances = constants["portfolio_gate_tolerances"]
    for candidate in profiles:
        if candidate == baseline:
            continue
        result = portfolio_gate(
            baseline_gate,
            gate_input(candidate),
            return_tolerance=float(tolerances["return_tolerance"]),
            sharpe_tolerance=float(tolerances["sharpe_tolerance"]),
            drawdown_tolerance=float(tolerances["drawdown_tolerance"]),
        )
        gate_diagnostics[candidate] = {
            **result,
            "diagnostic_only": True,
            "veto": False,
            "baseline": baseline,
            "note": "调用 incremental.portfolio_gate 既有默认容差；仅诊断，不另造硬门禁。",
        }

    source_time_classification: dict[str, Any] = {}
    source_time_classification["bk6"] = (
        source["results"]["r646"]["metrics"].get("robustness", {})
    )
    source_time_classification["ep_k6w15"] = (
        source["results"]["r647"]["metrics"].get("robustness", {})
    )
    for candidate, window_rows in monthly.items():
        for window, item in window_rows.items():
            source_time_classification.setdefault(candidate, {})
            if candidate in {"bk6", "ep_k6w15"} and window == "validation":
                item["source_time_classification"] = source_time_classification[candidate]
            item["veto"] = False

    return {
        "profiles": profiles,
        "relative_to_static13": relative,
        "portfolio_gate_diagnostics": gate_diagnostics,
        "monthly_diagnostics": monthly,
        "source_time_classification": source_time_classification,
        "source_stats_checks": source_checks,
        "primary_candidate": constants["primary_candidate"],
        "primary_profile": profiles[constants["primary_candidate"]],
    }


# ---------------------------------------------------------------------------
# research-only 因子集登记
# ---------------------------------------------------------------------------


def _retry_sleep(attempt: int, label: str) -> None:
    delay = min(30, 5 * (attempt + 1))
    print(
        f"R651: {label} lock busy; retry {attempt + 2}/10 in {delay}s",
        file=sys.stderr,
        flush=True,
    )
    time.sleep(delay)


def _catalog_for_registration() -> Any:
    data_dir = _paths()["data"]
    catalog = load_latest_catalog(data_dir)
    factor_id = _constants()["factor_set"]["factor_id"]
    if catalog is not None:
        present = {item.factor_id for item in catalog.factors}
        if factor_id in present:
            return catalog
    catalog = build_catalog(data_dir)
    for attempt in range(10):
        try:
            save_catalog(data_dir, catalog)
            return catalog
        except FileLockUnavailableError:
            if attempt == 9:
                raise
            _retry_sleep(attempt, "catalog")
    raise RuntimeError("unreachable")


def _factor_set_signature(version: Any) -> dict[str, Any]:
    constants = _constants()
    factor_set = constants["factor_set"]
    members = [item for item in version.members if item.factor_id == factor_set["factor_id"]]
    if len(members) != 1:
        raise RuntimeError("R651 research set must contain exactly one EP member")
    member = members[0]
    return {
        "factor_id": member.factor_id,
        "role": member.role,
        "membership_status": member.membership_status,
        "direction": member.direction,
        "weight": member.weight,
        "research_only": member.research_only,
        "scope": dict(version.scope),
    }


def _expected_factor_set_signature() -> dict[str, Any]:
    constants = _constants()
    factor_set = constants["factor_set"]
    return {
        "factor_id": factor_set["factor_id"],
        "role": "alpha",
        "membership_status": "watch",
        "direction": factor_set["direction"],
        "weight": factor_set["research_weight"],
        "research_only": True,
        "scope": {
            "asset_type": "stock",
            "universe": "hs300_current",
            "research_only": "true",
            "base_set_id": factor_set["base_set_id"],
            "base_set_version": str(factor_set["base_set_version"]),
            "strategy_layer_rule": "ep_k6_threshold",
            "weight_semantics": "research_overlay_weight_1p5_not_normalized_active_portfolio",
        },
    }


def _member_matches(
    version: Any,
    expected_member: Mapping[str, Any] | None = None,
) -> bool:
    if _factor_set_signature(version) != _expected_factor_set_signature():
        return False
    return not (
        expected_member is not None
        and version.members[0].model_dump(mode="json") != dict(expected_member)
    )


def _version_ledger_record(ledger: ResearchLedger, set_id: str, version: int) -> Any | None:
    matches = [
        record
        for record in ledger.records()
        if record.operation == "set_version_created"
        and record.set_id == set_id
        and record.set_version == version
    ]
    if len(matches) > 1:
        raise RuntimeError(f"R651 duplicate set_version_created records: {set_id} v{version}")
    return matches[0] if matches else None


def _head_ledger_record(ledger: ResearchLedger, set_id: str, version: int) -> Any | None:
    matches = [
        record
        for record in ledger.records()
        if record.operation == "set_head_changed"
        and record.set_id == set_id
        and record.set_version == version
        and record.verdict == "watch"
    ]
    if len(matches) > 1:
        raise RuntimeError(f"R651 duplicate set_head_changed records: {set_id} v{version}")
    return matches[0] if matches else None


def _ensure_factor_set(
    *,
    prereg_hash: str,
    input_hashes: Mapping[str, str],
) -> dict[str, Any]:
    paths = _paths()
    data_dir = paths["data"]
    constants = _constants()
    factor_set = constants["factor_set"]
    set_id = str(factor_set["set_id"])
    load_runtime_registry(data_dir)
    catalog = _catalog_for_registration()
    resolver = ReferenceResolver.from_current(data_dir)
    ledger = ResearchLedger(data_dir)
    store = FactorSetStore(data_dir, resolver=resolver, ledger=ledger, catalog=catalog)
    source = _load_source()
    input_bundle_sha = _canonical_sha256(dict(input_hashes))

    def evidence(path: Path, kind: str) -> dict[str, Any]:
        return {
            "kind": kind,
            "path": path.relative_to(data_dir).as_posix(),
            "sha256": "sha256:" + sha256(path),
        }

    evidence_refs = [
        evidence(paths["r645_result"], "risk_reward_source_result"),
        evidence(paths["r648b_result"], "value_factor_generalization"),
        evidence(paths["r647_result"], "subperiod_attribution"),
        evidence(paths["r646_result"], "subperiod_attribution"),
        evidence(paths["r644_result"], "bk6_confirmation"),
        evidence(paths["r630_result"], "static13_control"),
        {
            "kind": "research_input_bundle",
            "sha256": "sha256:" + input_bundle_sha,
            "preregistration_sha256": "sha256:" + prereg_hash,
        },
        {
            "kind": "strategy_layer_rule",
            "rule_id": "ep_k6_threshold",
            "rule": factor_set["strategy_layer_rule"],
            "factor_weight_impact": "none; gate is not encoded as a static factor weight",
            "source_result_sha256": "sha256:" + source["hashes"]["r645_result_sha256"],
        },
    ]
    raw_member = {
        "factor_id": factor_set["factor_id"],
        "role": "alpha",
        "membership_status": "watch",
        "direction": factor_set["direction"],
        "weight": factor_set["research_weight"],
        "research_only": True,
        "rationale": (
            "R645 K6/w1.5 是历史研究首选候选；按用户 2026-12-09 风险收益口径，"
            "高收益需与 excess Sharpe、Calmar、盈亏比和 MDD 联合展示。"
            "K=6 阈值属于 strategy-layer gate，不是静态因子权重。"
        ),
        "evidence_refs": evidence_refs,
    }
    normalized = store._normalise_member(raw_member)
    store._validate_members([normalized], active_head=False)
    expected_member = normalized.model_dump(mode="json")
    scope = _expected_factor_set_signature()["scope"]
    change_reason = (
        "登记 R651 research-only EP overlay：R645 K6/w1.5；"
        f"source R645={source['hashes']['r645_result_sha256']} "
        f"R648B={source['hashes']['r648b_result_sha256']} "
        f"R647={source['hashes']['r647_result_sha256']}；"
        f"input_bundle={input_bundle_sha}；watch only，active_version=null。"
    )

    head = store.head(set_id)
    if head is not None and head.state == "active":
        raise RuntimeError("R651 refuses to register into an active factor set")

    version: Any | None = None
    if head is not None and head.watch_version is not None:
        version = store.load_version(set_id, head.watch_version)
        if not _member_matches(version, expected_member):
            raise RuntimeError("R651 existing research factor set differs from frozen design")
    elif head is None:
        version_path = store._version_path(set_id, 1)
        if version_path.exists():
            version = store.load_version(set_id, 1)
            if not _member_matches(version, expected_member):
                raise RuntimeError("R651 partial research factor set differs from frozen design")
            if _version_ledger_record(ledger, set_id, version.version) is None:
                payload = {
                    "set_id": set_id,
                    "set_version": version.version,
                    "catalog_snapshot_id": version.catalog_snapshot_id,
                    "reason": version.change_reason,
                    "input_fingerprints": {"content_sha256": version.content_sha256},
                }
                for attempt in range(10):
                    try:
                        ledger.append("set_version_created", payload=payload)
                        break
                    except FileLockUnavailableError:
                        if attempt == 9:
                            raise
                        _retry_sleep(attempt, "set version ledger")
        else:
            for attempt in range(10):
                try:
                    version = store.create_version(
                        set_id,
                        [normalized],
                        parent_version=None,
                        expected_head_sha256=None,
                        change_reason=change_reason,
                        actor="research",
                        scope=scope,
                    )
                    break
                except FileLockUnavailableError:
                    if version_path.exists():
                        version = store.load_version(set_id, 1)
                        if not _member_matches(version, expected_member):
                            raise
                        if _version_ledger_record(ledger, set_id, version.version) is None:
                            payload = {
                                "set_id": set_id,
                                "set_version": version.version,
                                "catalog_snapshot_id": version.catalog_snapshot_id,
                                "reason": version.change_reason,
                                "input_fingerprints": {"content_sha256": version.content_sha256},
                            }
                            for ledger_attempt in range(10):
                                try:
                                    ledger.append("set_version_created", payload=payload)
                                    break
                                except FileLockUnavailableError:
                                    if ledger_attempt == 9:
                                        raise
                                    _retry_sleep(ledger_attempt, "set version ledger recovery")
                        break
                    if attempt == 9:
                        raise
                    _retry_sleep(attempt, "set version")
    else:
        raise RuntimeError(f"R651 factor set head is not a reusable watch head: {head.state}")

    if version is None:
        raise RuntimeError("R651 failed to create or load research factor set")
    store._validate_members(list(version.members), active_head=False)

    head = store.head(set_id)
    if head is None:
        for attempt in range(10):
            try:
                head = store.set_head(
                    set_id,
                    "watch",
                    version.version,
                    None,
                    "R651 research-only EP overlay；watch only，active_version=null。",
                    actor="research",
                )
                break
            except FileLockUnavailableError:
                if attempt == 9:
                    raise
                _retry_sleep(attempt, "set head")
    if head is None or head.state != "watch" or head.active_version is not None:
        raise RuntimeError("R651 factor set head is not watch-only")

    version_path = store._version_path(set_id, version.version)
    head_path = store._head_path(set_id)
    atomic_write_sidecar(version_path)
    atomic_write_sidecar(head_path)
    version_record = _version_ledger_record(ledger, set_id, version.version)
    head_record = _head_ledger_record(ledger, set_id, version.version)
    if version_record is None or head_record is None:
        raise RuntimeError("R651 factor set ledger records missing after registration")

    scoring = factor_set_to_scoring(version, research_only=True)
    if scoring.scoring.get(factor_set["factor_id"]) != factor_set["research_weight"]:
        raise RuntimeError("R651 research-only scoring view did not preserve EP weight 1.5")
    return {
        "set_id": set_id,
        "version": version.version,
        "version_path": version_path.relative_to(_project_root()).as_posix(),
        "version_file_sha256": sha256(version_path),
        "version_content_sha256": version.content_sha256,
        "head_path": head_path.relative_to(_project_root()).as_posix(),
        "head_file_sha256": sha256(head_path),
        "state": head.state,
        "active_version": head.active_version,
        "watch_version": head.watch_version,
        "watch_version_sha256": head.watch_version_sha256,
        "ledger_version_record_id": version_record.record_id,
        "ledger_head_record_id": head_record.record_id,
        "catalog_snapshot_id": version.catalog_snapshot_id,
        "member": version.members[0].model_dump(mode="json"),
        "scope": dict(version.scope),
        "research_only_scoring": scoring.model_dump(mode="json"),
        "research_only": True,
        "orders_generated": False,
        "production_enabled": False,
    }


# ---------------------------------------------------------------------------
# 运行、Markdown 与不可变发布
# ---------------------------------------------------------------------------


def _source_result_hashes(source: Mapping[str, Any]) -> list[str]:
    return [
        source["hashes"]["r645_result_sha256"],
        source["hashes"]["r644_result_sha256"],
        source["hashes"]["r630_result_sha256"],
        source["hashes"]["r648b_result_sha256"],
        source["hashes"]["r646_result_sha256"],
        source["hashes"]["r647_result_sha256"],
    ]


def _curve_recovery_document(runs: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    entries = []
    for key in sorted(runs):
        run = runs[key]
        entries.append(
            {
                "key": key,
                "candidate": run["candidate"],
                "source": run["source"],
                "source_variant": run["source_variant"],
                "window": run["window"],
                "cost": run["cost"],
                "run_id": run["run_id"],
                "manifest_path": run["manifest_path"],
                "manifest_sha256": run["expected_manifest_sha256"],
                "expected_curve_sha256": run["expected_curve_sha256"],
                "reconstructed_curve_sha256": run["reconstructed_curve_sha256"],
                "curve_points": run["curve_points"],
                "trade_count": len(run["trades"]),
                "stats_match": True,
            }
        )
    return {
        "method": "冻结 manifest/config 与 prepared matrix 的内存确定性重建；不调用 run_with_evidence，不写新 manifest。",
        "curve_count": len(entries),
        "all_curve_hashes_match": all(
            item["expected_curve_sha256"] == item["reconstructed_curve_sha256"]
            for item in entries
        ),
        "runs": entries,
    }


def _primary_summary(analysis: Mapping[str, Any]) -> dict[str, Any]:
    primary = _constants()["primary_candidate"]
    profiles = analysis["profiles"][primary]
    return {
        "candidate": primary,
        "full_2x": profiles["full"]["2x"],
        "full_3x": profiles["full"]["3x"],
        "full_5x": profiles["full"]["5x"],
        "train_2x": profiles["train"]["2x"],
        "validation_2x": profiles["validation"]["2x"],
        "recent_2x": profiles["recent"]["2x"],
        "portfolio_gate_diagnostic": analysis["portfolio_gate_diagnostics"].get(primary),
        "monthly_validation": analysis["monthly_diagnostics"][primary]["validation"],
        "source_time_classification": analysis["source_time_classification"].get(primary),
    }


def run_study(root: Path | None = None) -> dict[str, Any]:
    binding = _verify_binding()
    source = binding["source"]
    paths = _paths()
    manifest_dir = paths["data"] / "backtest_runs"
    manifest_count_before = len(list(manifest_dir.glob("*.json")))
    print("R651: loading prepared matrices", flush=True)
    prepared_r645 = _load_prepared_r645()
    _load_prepared_r648b()
    print("R651: loading HS300 benchmark returns", flush=True)
    index_returns = _index_returns(prepared_r645["service"])
    print("R651: reconstructing 45 frozen curves", flush=True)
    runs = _recover_curves(source)
    manifest_count_after = len(list(manifest_dir.glob("*.json")))
    if manifest_count_after != manifest_count_before:
        raise RuntimeError(
            "R651 replay created backtest manifests: "
            f"{manifest_count_before} -> {manifest_count_after}"
        )
    print("R651: computing risk/reward profiles", flush=True)
    analysis = _analyze_runs(runs, source, index_returns)
    curve_recovery = _curve_recovery_document(runs)
    if not curve_recovery["all_curve_hashes_match"]:
        raise RuntimeError("R651 curve recovery document contains mismatch")

    print("R651: registering research-only factor set", flush=True)
    factor_registration = _ensure_factor_set(
        prereg_hash=binding["preregistration_sha256"],
        input_hashes=binding["input_hashes"],
    )

    source_consistency = {
        "source_result_hashes": dict(source["hashes"]),
        "manifest_counts": dict(source["manifest_counts"]),
        "manifest_count_before": manifest_count_before,
        "manifest_count_after": manifest_count_after,
        "new_backtest_manifests_created": manifest_count_after - manifest_count_before,
        "prepared_matrix_binding_sha256": source["prepared_matrix_binding_sha256"],
        "score_binding_sha256": source["score_binding_sha256"],
        "r648b_prepared_matrix_binding_sha256": source["r648b_prepared_matrix_binding_sha256"],
        "r648b_score_binding_sha256": source["r648b_score_binding_sha256"],
        "research_ids": ["R630", "R644", "R645", "R646", "R647", "R648B"],
        "used_manifest_count": len(source["manifest_hashes"]),
        "source_rows": len(source["rows"]),
    }
    standard_validation = _standard_validation_declaration()
    metrics = {
        "standard_validation": standard_validation,
        "design": binding["prereg"]["parameters"],
        "curve_recovery": curve_recovery,
        "source_consistency": source_consistency,
        "risk_reward": analysis,
        "primary_summary": _primary_summary(analysis),
        "factor_library_registration": factor_registration,
        "diagnostic_policy": {
            "monthly_positive_ratio": "diagnostic_only_no_veto",
            "worst_month": "diagnostic_only_no_veto",
            "time_concentrated": "diagnostic_only_no_veto",
            "portfolio_gate": "diagnostic_only_no_veto",
            "cost_5x": "stress_disclosure_only",
        },
    }
    gate_results = {
        "pass": True,
        "source_hashes_verified": True,
        "all_45_curve_hashes_match": curve_recovery["all_curve_hashes_match"],
        "all_45_stats_match": all(
            all(
                checks[field]
                for field in (
                    "total_return",
                    "annual_return",
                    "max_drawdown",
                    "sharpe",
                    "n_trades",
                    "cumulative_relative",
                    "annualized_relative",
                )
            )
            for checks in analysis["source_stats_checks"].values()
        ),
        "manifest_counts_unchanged": manifest_count_after == manifest_count_before,
        "portfolio_gate_diagnostics": analysis["portfolio_gate_diagnostics"],
        "monthly_diagnostic_only": True,
        "time_concentration_diagnostic_only": True,
        "factor_set_watch_only": (
            factor_registration["state"] == "watch"
            and factor_registration["active_version"] is None
        ),
    }
    negative_knowledge = [
        "cash_quality K6/w1.5 的 validation 年化超额为负且未过 R648B 的 -2% 噪声底线，不能把同机制推广视为成功。",
        "B_K6 与 K6/w1.5 在 R646/R647 的 validation 月度/季度诊断中均被标记 time_concentrated；按用户 2026-12-09 口径该标签只披露，不单独否决。",
        "R651 不改变 R644/R645/R648B 的原结论、BH-FDR、gate 或参数选择。",
        "没有前向 OOS，因此新因子集只能 watch/research_only，不能 active 或生产使用。",
    ]
    payload = {
        "schema_version": 1,
        "research_id": _constants()["research_id"],
        "research_type": RESEARCH_TYPE,
        "runner": _constants()["runner"],
        "runner_sha256": sha256(Path(__file__).resolve()),
        "preregistration_sha256": binding["preregistration_sha256"],
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "conclusion": "watch_only",
        "gate_results": gate_results,
        "metrics": metrics,
        "source_result_hashes": _source_result_hashes(source),
        "formal_evidence": None,
        "known_limits": _known_limits(),
        "negative_knowledge": negative_knowledge,
        "output_policy": _output_policy(),
    }
    envelope = ResearchResultEnvelope.model_validate(payload)
    errors = validate_result_for_preregistration(
        ResearchPreregistration.model_validate(binding["prereg"]),
        envelope,
        preregistration_sha256=binding["preregistration_sha256"],
    )
    if errors:
        raise RuntimeError(f"R651 contract errors before publish: {errors}")
    return payload


def _pct(value: Any, digits: int = 2) -> str:
    if value is None:
        return "unknown"
    return f"{float(value) * 100:.{digits}f}%"


def _num(value: Any, digits: int = 2) -> str:
    if value is None:
        return "unknown"
    return f"{float(value):.{digits}f}"


def _md_table(headers: Sequence[str], rows: Sequence[Sequence[Any]]) -> list[str]:
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    for row in rows:
        lines.append("| " + " | ".join(str(item) for item in row) + " |")
    return lines


def _render_markdown(payload: Mapping[str, Any]) -> str:
    metrics = payload["metrics"]
    analysis = metrics["risk_reward"]
    profiles = analysis["profiles"]
    labels = {
        key: spec["label"] for key, spec in _constants()["candidates"].items()
    }
    primary = metrics["primary_summary"]
    lines: list[str] = [
        "# R651 EP 门控候选风险调整后收益审计与研究因子集登记",
        "",
        "## 1. 结论",
        "",
        f"- 研究类型：`{payload['research_type']}`；结论：`{payload['conclusion']}`。",
        f"- 首选候选：`{primary['candidate']}`（{labels[primary['candidate']]}）。",
        "- 主评价按风险调整后超额联合展示：年化超额、excess Sharpe、Calmar、平均盈亏比、profit factor 与 MDD；不设月度盈利硬门槛。",
        "- 月度正负、最差月、time_concentrated 与 portfolio_gate 均只作诊断，不单独否决。",
        "- 新因子集仅 watch/research-only，`active_version=null`，不生成订单或生产启用。",
        "",
        "### 1.1 K6/w1.5 主画像",
        "",
    ]
    primary_rows = []
    for group, label in (
        ("full_2x", "full 2x"),
        ("full_3x", "full 3x"),
        ("full_5x", "full 5x"),
        ("train_2x", "train 2x"),
        ("validation_2x", "validation 2x"),
        ("recent_2x", "recent 2x"),
    ):
        item = primary[group]
        primary_rows.append([
            label,
            _pct(item["annualized_return"]),
            _pct(item["annualized_excess"]),
            _pct(item["cumulative_excess"]),
            _num(item["sharpe"]),
            _num(item["excess_sharpe"]),
            _num(item["sortino"]),
            _num(item["calmar"]),
            _pct(item["max_drawdown"]),
            _num(item["avg_win_loss_ratio"]),
            _num(item["profit_factor"]),
            _pct(item["win_rate"]),
        ])
    lines.extend(_md_table(
        ["窗口/成本", "年化绝对", "年化超额", "累计超额", "Sharpe", "超额Sharpe", "Sortino", "Calmar", "MDD", "盈亏比", "ProfitFactor", "胜率"],
        primary_rows,
    ))
    lines.extend([
        "",
        "## 2. 候选全窗 2x / 3x / 5x 对比",
        "",
    ])
    comparison_rows = []
    for candidate in _constants()["candidates"]:
        for cost in ("2x", "3x", "5x"):
            item = profiles[candidate]["full"][cost]
            comparison_rows.append([
                labels[candidate],
                cost,
                _pct(item["annualized_return"]),
                _pct(item["annualized_excess"]),
                _num(item["excess_sharpe"]),
                _num(item["calmar"]),
                _num(item["avg_win_loss_ratio"]),
                _num(item["profit_factor"]),
                _pct(item["max_drawdown"]),
                _num(item["downside_capture_hs300"]),
                _num(item["upside_capture_hs300"]),
            ])
    lines.extend(_md_table(
        ["候选", "成本", "年化绝对", "年化超额", "超额Sharpe", "Calmar", "盈亏比", "ProfitFactor", "MDD", "下行捕获", "上行捕获"],
        comparison_rows,
    ))
    lines.extend([
        "",
        "## 3. 2x 分窗口对比",
        "",
    ])
    window_rows = []
    for candidate in _constants()["candidates"]:
        for window in ("full", "train", "validation", "recent"):
            item = profiles[candidate][window]["2x"]
            window_rows.append([
                labels[candidate],
                window,
                _pct(item["annualized_return"]),
                _pct(item["annualized_excess"]),
                _num(item["excess_sharpe"]),
                _num(item["sortino"]),
                _num(item["calmar"]),
                _num(item["avg_win_loss_ratio"]),
                _pct(item["max_drawdown"]),
                _pct(item["worst_day"]["return"]),
            ])
    lines.extend(_md_table(
        ["候选", "窗口", "年化绝对", "年化超额", "超额Sharpe", "Sortino", "Calmar", "盈亏比", "MDD", "最差日"],
        window_rows,
    ))
    lines.extend([
        "",
        "## 4. 相对 static13 的组合增量（2x，候选减 baseline）",
        "",
    ])
    relative_rows = []
    for candidate, windows in analysis["relative_to_static13"].items():
        for window in ("full", "train", "validation", "recent"):
            item = windows[window]["2x"]
            relative_rows.append([
                labels[candidate],
                window,
                _pct(item["annualized_return"]),
                _pct(item["annualized_excess"]),
                _num(item["excess_sharpe"], 3),
                _num(item["calmar"], 3),
                _num(item["avg_win_loss_ratio"], 3),
                _pct(item["max_drawdown"]),
            ])
    lines.extend(_md_table(
        ["候选", "窗口", "年化绝对Δ", "年化超额Δ", "超额SharpeΔ", "CalmarΔ", "盈亏比Δ", "MDDΔ"],
        relative_rows,
    ))
    lines.extend([
        "",
        "## 5. portfolio_gate 既有容差诊断",
        "",
        "- 以下调用 `incremental.portfolio_gate` 的既有默认：return 1pp、Sharpe 0.05、MDD 2pp。",
        "- 该结果是诊断，不是 R651 新硬门禁；`pass=false` 不会否决因子。",
        "",
    ])
    gate_rows = []
    for candidate, item in analysis["portfolio_gate_diagnostics"].items():
        failed = [key for key, value in item["checks"].items() if not value]
        gate_rows.append([
            labels[candidate],
            "pass" if item["pass"] else "diagnostic_fail",
            _pct(item["deltas"]["full_2x_annual_return"]),
            _pct(item["deltas"]["recent_2x_total_return"]),
            ", ".join(failed) if failed else "none",
        ])
    lines.extend(_md_table(
        ["候选", "诊断状态", "full2x年化Δ", "recent2x累计Δ", "未过检查"],
        gate_rows,
    ))
    lines.extend([
        "",
        "## 6. 月度与时间集中度（仅诊断，不否决）",
        "",
    ])
    monthly_rows = []
    for candidate in _constants()["candidates"]:
        item = analysis["monthly_diagnostics"][candidate]["validation"]
        monthly_rows.append([
            labels[candidate],
            f"{item['positive_excess_months']}/{item['months']}",
            _pct(item["positive_ratio"]),
            _pct(item["best_excess_month"]["excess"]) if item["best_excess_month"] else "unknown",
            _pct(item["worst_excess_month"]["excess"]) if item["worst_excess_month"] else "unknown",
            _pct(item["worst_strategy_month"]["strategy_return"]) if item["worst_strategy_month"] else "unknown",
            _num(item["top2_positive_share"], 3),
            "yes" if item["time_concentrated_diagnostic"] else "no",
        ])
    lines.extend(_md_table(
        ["候选", "validation正超额月", "正值比例", "最佳超额月", "最差超额月", "最差策略月", "top2集中度", "time_concentrated诊断"],
        monthly_rows,
    ))
    lines.extend([
        "- R646/R647 的 `time_concentrated` 保留原分类，但按用户 2026-12-09 规范只作风险披露。",
        "- 月度正超额比例、最差月与集中度均不进入 R651 否决条件。",
        "",
        "## 7. research-only 因子集登记",
        "",
    ])
    registration = metrics["factor_library_registration"]
    lines.extend([
        f"- set_id：`{registration['set_id']}`；version：`v{registration['version']}`。",
        f"- 版本文件：`{registration['version_path']}`；文件 SHA-256：`{registration['version_file_sha256']}`。",
        f"- content_sha256：`{registration['version_content_sha256']}`。",
        f"- state：`{registration['state']}`；active_version：`{registration['active_version']}`；watch_version：`{registration['watch_version']}`。",
        f"- 成员：`{registration['member']['factor_id']}`，role=`{registration['member']['role']}`，membership_status=`{registration['member']['membership_status']}`，direction=`{registration['member']['direction']}`，weight=`{registration['member']['weight']}`，research_only=`{registration['member']['research_only']}`。",
        f"- strategy-layer rule：`{registration['scope']['strategy_layer_rule']}`；K=6 阈值未伪装成静态因子权重。",
        f"- ledger：set version `{registration['ledger_version_record_id']}`；set head `{registration['ledger_head_record_id']}`。",
        "- `uf_cash_quality` 与 `log_amount` 未登记为 active；cash_quality 的泛化失败如实保留在负知识中。",
        "",
        "## 8. 曲线与源结果核对",
        "",
        f"- 曲线重建：{metrics['curve_recovery']['curve_count']}/45，curve SHA-256 全部匹配：{metrics['curve_recovery']['all_curve_hashes_match']}。",
        f"- 运行前后 backtest manifest：{metrics['source_consistency']['manifest_count_before']} → {metrics['source_consistency']['manifest_count_after']}；新增 {metrics['source_consistency']['new_backtest_manifests_created']}。",
        f"- 使用源 manifest 引用：{metrics['source_consistency']['used_manifest_count']}。",
        "",
        "### 8.1 45 条曲线哈希",
        "",
    ])
    curve_rows = []
    for item in metrics["curve_recovery"]["runs"]:
        curve_rows.append([
            item["candidate"],
            item["window"],
            item["cost"],
            f"`{item['run_id']}`",
            f"`{item['manifest_sha256']}`",
            f"`{item['expected_curve_sha256']}`",
        ])
    lines.extend(_md_table(
        ["候选", "窗口", "成本", "run_id", "manifest sha256", "curve sha256"],
        curve_rows,
    ))
    lines.extend([
        "",
        "## 9. 负知识与限制",
        "",
    ])
    for item in payload["negative_knowledge"]:
        lines.append(f"- {item}")
    for item in payload["known_limits"]:
        lines.append(f"- {item}")
    lines.extend([
        "",
        "## 10. 输出策略",
        "",
        f"- active_version：`{payload['output_policy']['active_version']}`。",
        f"- orders_generated：`{payload['output_policy']['orders_generated']}`。",
        f"- paper_target_generated：`{payload['output_policy']['paper_target_generated']}`。",
        f"- production_enabled：`{payload['output_policy']['production_enabled']}`。",
        "",
    ])
    return "\n".join(lines)


def _publish_with_retry(
    *,
    result: ResearchResultEnvelope,
    markdown: str,
) -> Any:
    paths = _paths()
    for attempt in range(10):
        try:
            return publish_research_artifacts(
                paths["data"],
                preregistration_path=paths["prereg"],
                result=result,
                markdown=markdown,
                operation="r651_ep_risk_reward_library_published",
            )
        except FileLockUnavailableError:
            if attempt == 9:
                raise
            _retry_sleep(attempt, "research ledger publish")
    raise RuntimeError("unreachable")


def publish_result(payload: Mapping[str, Any]) -> dict[str, Any]:
    envelope = ResearchResultEnvelope.model_validate(payload)
    published = _publish_with_retry(
        result=envelope,
        markdown=_render_markdown(payload),
    )
    return published.__dict__


def preflight(root: Path | None = None) -> dict[str, Any]:
    paths = _paths()
    binding = _verify_binding()
    if not paths["result"].exists() and not paths["markdown"].exists():
        return {
            "state": "frozen_unrun",
            "preregistration_sha256": binding["preregistration_sha256"],
            "input_hash_count": len(binding["input_hashes"]),
            "curve_count": _constants()["curve_count"],
        }
    if not paths["result"].is_file() or not paths["markdown"].is_file():
        raise RuntimeError("R651 result pair incomplete")
    result_hash = verify_sidecar(paths["result"])
    markdown_hash = verify_sidecar(paths["markdown"])
    result = ResearchResultEnvelope.model_validate_json(paths["result"].read_bytes())
    preregistration = ResearchPreregistration.model_validate(binding["prereg"])
    errors = validate_result_for_preregistration(
        preregistration,
        result,
        preregistration_sha256=binding["preregistration_sha256"],
    )
    if errors:
        raise RuntimeError(f"R651 contract errors: {errors}")
    if result.gate_results.get("pass") is not True:
        raise RuntimeError("R651 descriptive evidence gate failed")
    ledger = audit_research_bindings(
        paths["data"],
        [
            {
                "name": "r651_ep_risk_reward_library",
                "operation": "r651_ep_risk_reward_library_published",
                "research_id": _constants()["research_id"],
                "evidence_paths": [str(paths["result"]), str(paths["markdown"])],
            }
        ],
    )
    if len(ledger) != 1:
        raise RuntimeError("R651 ledger audit did not return exactly one record")
    registration = result.metrics["factor_library_registration"]
    store = FactorSetStore(paths["data"])
    head = store.head(registration["set_id"])
    if head is None or head.state != "watch" or head.active_version is not None:
        raise RuntimeError("R651 factor set head is not watch-only")
    version = store.load_version(registration["set_id"], registration["version"])
    if not _member_matches(version, registration["member"]):
        raise RuntimeError("R651 factor set version differs from published registration")
    version_path = (
        paths["data"]
        / "factor_research"
        / "sets"
        / registration["set_id"]
        / "versions"
        / f"v{registration['version']:04d}.json"
    )
    head_path = paths["data"] / "factor_research" / "sets" / registration["set_id"] / "head.json"
    verify_sidecar(version_path)
    verify_sidecar(head_path)
    return {
        "state": "published",
        "preregistration_sha256": binding["preregistration_sha256"],
        "result_sha256": result_hash,
        "markdown_sha256": markdown_hash,
        "runner_sha256": sha256(Path(__file__).resolve()),
        "gate": result.gate_results,
        "conclusion": result.conclusion,
        "primary_candidate": result.metrics.get("primary_summary", {}).get("candidate"),
        "factor_set": {
            "set_id": registration["set_id"],
            "version": registration["version"],
            "version_content_sha256": registration["version_content_sha256"],
            "state": head.state,
            "active_version": head.active_version,
        },
        "ledger_record_id": ledger[0]["record_id"],
        "ledger_record_hash": ledger[0]["record_hash"],
    }


def _write_attempt(exc: Exception) -> None:
    paths = _paths()
    if paths["attempt"].exists():
        return
    payload = {
        "research_id": "R651",
        "research_type": RESEARCH_TYPE,
        "failed_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "error_type": type(exc).__name__,
        "error": str(exc),
        "traceback": traceback.format_exc(),
        "runner_sha256": sha256(Path(__file__).resolve()),
        "known_limits": "失败 attempt；冻结预注册不覆盖，后续按规范改用 R651A。",
    }
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    _write_immutable(paths["attempt"], raw)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument("--design-check", action="store_true")
    args = parser.parse_args()
    try:
        if args.freeze_preregistration:
            path = freeze_preregistration()
            print(
                json.dumps(
                    {
                        "preregistration": path.relative_to(_project_root()).as_posix(),
                        "preregistration_sha256": verify_sidecar(path),
                    },
                    ensure_ascii=False,
                )
            )
            return 0
        if args.design_check:
            print(json.dumps(_design(), ensure_ascii=False, indent=2, sort_keys=True, default=str))
            return 0
        if args.preflight:
            print(json.dumps(preflight(), ensure_ascii=False, indent=2, sort_keys=True, default=str))
            return 0
        paths = _paths()
        if paths["result"].exists() or paths["markdown"].exists():
            raise FileExistsError("R651 result already exists")
        payload = run_study()
        published = publish_result(payload)
        print(
            json.dumps(
                {
                    "research_id": payload["research_id"],
                    "conclusion": payload["conclusion"],
                    "primary_candidate": payload["metrics"]["primary_summary"]["candidate"],
                    "factor_set": {
                        "set_id": payload["metrics"]["factor_library_registration"]["set_id"],
                        "version": payload["metrics"]["factor_library_registration"]["version"],
                        "content_sha256": payload["metrics"]["factor_library_registration"]["version_content_sha256"],
                    },
                    "published_result": str(published.get("result_path")),
                    "result_sha256": published.get("result_sha256"),
                    "markdown_sha256": published.get("markdown_sha256"),
                    "ledger_record_id": published.get("ledger_record_id"),
                },
                ensure_ascii=False,
            )
        )
        return 0
    except Exception as exc:  # noqa: BLE001 - fail-closed attempt evidence
        if not args.freeze_preregistration and not args.design_check and not args.preflight:
            try:
                _write_attempt(exc)
            except Exception as evidence_exc:  # noqa: BLE001
                print(f"R651: attempt evidence write failed: {evidence_exc}", file=sys.stderr)
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
