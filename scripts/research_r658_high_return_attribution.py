#!/usr/bin/env python3
"""R658: read-only return attribution for the two R657A high-return candidates.

R658 derives period returns, drawdown episodes and trade-contribution
concentration from the published R657A result. It may deterministically replay
six frozen 2x curves in memory, but every replay must exactly match the
published curve SHA-256, stats and trade count before any attribution is
reported. R658 never selects parameters, promotes a factor, creates an active
version, or generates orders.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import sys
from collections import defaultdict
from datetime import date, datetime
from functools import cache
from pathlib import Path
from typing import Any, Mapping, Sequence


def _project_root() -> Path:
    return Path(__file__).resolve().parents[1]


def _ensure_backend_path() -> None:
    backend = str(_project_root() / "backend")
    if backend not in sys.path:
        sys.path.insert(0, backend)


_ensure_backend_path()

RESEARCH_ID = "R658"
RESEARCH_TYPE = "derived_analysis_only"
RUNNER = "scripts/research_r658_high_return_attribution.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/"
    "r658_high_return_attribution_preregistration.json"
)
VARIANTS = {
    "base_k6": {
        "role": "base",
        "label": "base_k6",
        "description": "K6/w1.5 baseline",
    },
    "k6_cq_w0p25": {
        "role": "k6_cash_quality_w0p25",
        "label": "K6 cash-quality 0.25",
        "description": "K6/w1.5 + cash-quality residual weight 0.25",
    },
    "k7_cq_w0p25": {
        "role": "k7_cash_quality_w0p25",
        "label": "K7 cash-quality 0.25",
        "description": "K7/w1.5 + cash-quality residual weight 0.25",
    },
}
VARIANT_ORDER = ("base_k6", "k6_cq_w0p25", "k7_cq_w0p25")
VARIANT_LABELS = {key: value["label"] for key, value in VARIANTS.items()}
REPLAY_WINDOWS = ("full", "validation")
REPLAY_COST = "2x"
OUTER_WINDOWS = {
    "full": {"start": "2022-05-05", "end": "2026-11-05"},
    "validation": {"start": "2025-01-01", "end": "2025-10-13"},
}


def output_policy() -> dict[str, Any]:
    return {
        "active_version": None,
        "orders_generated": False,
        "paper_target_generated": False,
        "production_enabled": False,
    }


def replay_plan() -> tuple[dict[str, str], ...]:
    return tuple(
        {
            "variant": variant,
            "window": window,
            "cost": REPLAY_COST,
            "start": OUTER_WINDOWS[window]["start"],
            "end": OUTER_WINDOWS[window]["end"],
        }
        for variant in VARIANT_ORDER
        for window in REPLAY_WINDOWS
    )


def _round(value: float, digits: int = 8) -> float:
    return round(float(value), digits)


def _period_key(day: str, frequency: str) -> str:
    if frequency == "monthly":
        return day[:7]
    if frequency == "quarterly":
        month = int(day[5:7])
        return f"{day[:4]}Q{((month - 1) // 3) + 1}"
    if frequency == "annual":
        return day[:4]
    raise ValueError(f"unsupported period frequency: {frequency}")


def _compound(values: Sequence[float]) -> float:
    result = 1.0
    for value in values:
        result *= 1.0 + float(value)
    return _round(result - 1.0)


def _max_drawdown(values: Sequence[float]) -> float:
    equity = 1.0
    peak = 1.0
    worst = 0.0
    for value in values:
        equity *= 1.0 + float(value)
        peak = max(peak, equity)
        if peak > 0.0:
            worst = min(worst, equity / peak - 1.0)
    return _round(worst)


def period_summary(
    strategy_returns: Mapping[str, float],
    benchmark_returns: Mapping[str, float],
    *,
    frequency: str,
) -> list[dict[str, Any]]:
    strategy_periods: dict[str, list[tuple[str, float]]] = defaultdict(list)
    benchmark_periods: dict[str, list[tuple[str, float]]] = defaultdict(list)
    for day, value in strategy_returns.items():
        if math.isfinite(float(value)):
            strategy_periods[_period_key(str(day)[:10], frequency)].append(
                (str(day)[:10], float(value))
            )
    for day, value in benchmark_returns.items():
        if math.isfinite(float(value)):
            benchmark_periods[_period_key(str(day)[:10], frequency)].append(
                (str(day)[:10], float(value))
            )
    rows: list[dict[str, Any]] = []
    for period in sorted(strategy_periods):
        strategy_values = [value for _day, value in sorted(strategy_periods[period])]
        benchmark_values = [
            value for _day, value in sorted(benchmark_periods.get(period, []))
        ]
        strategy_return = _compound(strategy_values)
        benchmark_return = _compound(benchmark_values)
        rows.append(
            {
                "period": period,
                "observations": len(strategy_values),
                "benchmark_observations": len(benchmark_values),
                "strategy_return": strategy_return,
                "benchmark_return": benchmark_return,
                "excess": _round(strategy_return - benchmark_return),
                "strategy_mdd": _max_drawdown(strategy_values),
                "benchmark_mdd": _max_drawdown(benchmark_values),
            }
        )
    return rows


def _calendar_days(start: str, end: str) -> int:
    return (date.fromisoformat(end) - date.fromisoformat(start)).days


def drawdown_episodes(curve: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    if len(curve) < 2:
        return []
    rows = sorted(
        (
            {"date": str(point["date"])[:10], "value": float(point["value"])}
            for point in curve
            if math.isfinite(float(point["value"]))
        ),
        key=lambda item: item["date"],
    )
    if len(rows) < 2:
        return []
    episodes: list[dict[str, Any]] = []
    peak_index = 0
    peak_value = rows[0]["value"]
    in_drawdown = False
    trough_index = 0
    trough_value = peak_value
    for index in range(1, len(rows)):
        value = rows[index]["value"]
        if value >= peak_value:
            if in_drawdown:
                episodes.append(
                    _drawdown_episode(
                        rows,
                        peak_index=peak_index,
                        peak_value=peak_value,
                        trough_index=trough_index,
                        trough_value=trough_value,
                        recovery_index=index,
                    )
                )
            peak_index = index
            peak_value = value
            in_drawdown = False
            trough_index = index
            trough_value = value
            continue
        if not in_drawdown:
            in_drawdown = True
            trough_index = index
            trough_value = value
        elif value < trough_value:
            trough_index = index
            trough_value = value
    if in_drawdown:
        episodes.append(
            _drawdown_episode(
                rows,
                peak_index=peak_index,
                peak_value=peak_value,
                trough_index=trough_index,
                trough_value=trough_value,
                recovery_index=None,
            )
        )
    return episodes


def _drawdown_episode(
    rows: Sequence[Mapping[str, Any]],
    *,
    peak_index: int,
    peak_value: float,
    trough_index: int,
    trough_value: float,
    recovery_index: int | None,
) -> dict[str, Any]:
    peak_date = str(rows[peak_index]["date"])
    trough_date = str(rows[trough_index]["date"])
    recovery_date = (
        str(rows[recovery_index]["date"]) if recovery_index is not None else None
    )
    return {
        "peak_date": peak_date,
        "trough_date": trough_date,
        "recovery_date": recovery_date,
        "peak_value": _round(peak_value),
        "trough_value": _round(trough_value),
        "max_drawdown": _round(trough_value / peak_value - 1.0),
        "trading_days_to_trough": trough_index - peak_index,
        "trading_days_to_recovery": (
            recovery_index - trough_index if recovery_index is not None else None
        ),
        "calendar_days_to_trough": _calendar_days(peak_date, trough_date),
        "calendar_days_to_recovery": (
            _calendar_days(trough_date, recovery_date)
            if recovery_date is not None
            else None
        ),
        "recovered": recovery_date is not None,
    }


def concentration_metrics(contributions: Mapping[str, float]) -> dict[str, Any]:
    positive = sorted(
        (
            (str(key), float(value))
            for key, value in contributions.items()
            if math.isfinite(float(value)) and float(value) > 0.0
        ),
        key=lambda item: (-item[1], item[0]),
    )
    total = sum(value for _key, value in positive)
    if total <= 0.0:
        return {
            "positive_contributors": 0,
            "total_positive_pnl": 0.0,
            "top1_share": None,
            "top5_share": None,
            "hhi": None,
            "top1": None,
            "top5": [],
        }
    shares = [(key, value / total) for key, value in positive]
    return {
        "positive_contributors": len(shares),
        "total_positive_pnl": _round(total),
        "top1_share": _round(shares[0][1]),
        "top5_share": _round(sum(share for _key, share in shares[:5])),
        "hhi": _round(sum(share * share for _key, share in shares)),
        "top1": {"key": shares[0][0], "share": _round(shares[0][1])},
        "top5": [
            {"key": key, "share": _round(share)}
            for key, share in shares[:5]
        ],
    }


def validate_replay(
    *,
    source: Mapping[str, Any],
    curve_sha256: str,
    stats: Mapping[str, Any],
    trade_count: int,
) -> dict[str, bool]:
    expected_curve = str(source["metrics"]["comparison"]["curve_sha256"])
    checks = {
        "curve_sha_match": str(curve_sha256) == expected_curve,
        "stats_match": dict(stats) == dict(source["stats"]),
        "trade_count_match": int(trade_count) == int(source["trade_count"]),
    }
    failed = [name for name, passed in checks.items() if not passed]
    if failed:
        raise RuntimeError(f"R658 replay mismatch: {', '.join(failed)}")
    return checks


def curve_returns(curve: Sequence[Mapping[str, Any]]) -> dict[str, float]:
    output: dict[str, float] = {}
    for index in range(1, len(curve)):
        previous = float(curve[index - 1]["value"])
        current = float(curve[index]["value"])
        if previous > 0.0:
            output[str(curve[index]["date"])[:10]] = current / previous - 1.0
    return output


def top_drawdown_episodes(episodes: Sequence[Mapping[str, Any]], limit: int = 5) -> list[dict[str, Any]]:
    return [
        dict(row)
        for row in sorted(
            episodes,
            key=lambda row: (float(row["max_drawdown"]), str(row["trough_date"])),
        )[:limit]
    ]


def _aggregate_contributions(
    trades: Sequence[Mapping[str, Any]],
    *,
    key_field: str,
    industry_by_symbol: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    groups: dict[str, dict[str, Any]] = {}
    missing_industry = 0
    for trade in trades:
        symbol = str(trade.get("symbol") or "")
        if not symbol:
            raise RuntimeError("R658 trade contribution missing symbol")
        if key_field == "symbol":
            key = symbol
            display = str(trade.get("name") or symbol)
        elif key_field == "industry":
            industry = (industry_by_symbol or {}).get(symbol)
            if industry is None:
                industry = "UNKNOWN"
                missing_industry += 1
            key = str(industry)
            display = key
        else:
            raise ValueError(f"unsupported contribution key: {key_field}")
        pnl_amount = trade.get("pnl_amount")
        if not isinstance(pnl_amount, (int, float)) or isinstance(pnl_amount, bool):
            raise RuntimeError(f"R658 trade contribution missing pnl_amount: {symbol}")
        amount = float(pnl_amount)
        if not math.isfinite(amount):
            raise RuntimeError(f"R658 trade contribution non-finite pnl_amount: {symbol}")
        pnl_pct = trade.get("pnl_pct")
        row = groups.setdefault(
            key,
            {
                "key": key,
                "display": display,
                "trade_count": 0,
                "win_count": 0,
                "loss_count": 0,
                "gross_profit": 0.0,
                "gross_loss": 0.0,
                "net_pnl": 0.0,
                "_pnl_pct_sum": 0.0,
                "_pnl_pct_count": 0,
            },
        )
        row["trade_count"] += 1
        row["net_pnl"] += amount
        if amount > 0.0:
            row["win_count"] += 1
            row["gross_profit"] += amount
        elif amount < 0.0:
            row["loss_count"] += 1
            row["gross_loss"] += amount
        if isinstance(pnl_pct, (int, float)) and not isinstance(pnl_pct, bool):
            value = float(pnl_pct)
            if math.isfinite(value):
                row["_pnl_pct_sum"] += value
                row["_pnl_pct_count"] += 1
    rows: list[dict[str, Any]] = []
    for row in groups.values():
        pct_count = int(row.pop("_pnl_pct_count"))
        pct_sum = float(row.pop("_pnl_pct_sum"))
        row["net_pnl"] = _round(row["net_pnl"])
        row["gross_profit"] = _round(row["gross_profit"])
        row["gross_loss"] = _round(row["gross_loss"])
        row["win_rate"] = _round(row["win_count"] / row["trade_count"])
        row["mean_pnl_pct"] = _round(pct_sum / pct_count) if pct_count else None
        rows.append(row)
    rows.sort(key=lambda row: (-float(row["net_pnl"]), str(row["key"])))
    concentration = concentration_metrics(
        {str(row["key"]): float(row["net_pnl"]) for row in rows}
    )
    return {
        "rows": rows,
        "concentration": concentration,
        "industry_coverage": (
            _round(1.0 - missing_industry / len(trades)) if trades else None
        ),
        "missing_industry_trade_count": missing_industry,
    }


def build_profile(
    replay: Mapping[str, Any],
    *,
    benchmark_returns: Mapping[str, float],
    industry_by_symbol: Mapping[str, str],
) -> dict[str, Any]:
    curve = list(replay["curve"])
    strategy_returns = curve_returns(curve)
    annual = period_summary(strategy_returns, benchmark_returns, frequency="annual")
    quarterly = period_summary(strategy_returns, benchmark_returns, frequency="quarterly")
    monthly = period_summary(strategy_returns, benchmark_returns, frequency="monthly")
    episodes = drawdown_episodes(curve)
    trades = list(replay.get("trades") or [])
    symbol = _aggregate_contributions(trades, key_field="symbol")
    industry = _aggregate_contributions(
        trades,
        key_field="industry",
        industry_by_symbol=industry_by_symbol,
    )
    return {
        "variant": replay["variant"],
        "window": replay["window"],
        "cost": replay["cost"],
        "stats": dict(replay.get("stats") or {}),
        "curve_sha256": hashlib.sha256(
            json.dumps(curve, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest(),
        "periods": {
            "annual": annual,
            "quarterly": quarterly,
            "monthly": monthly,
        },
        "drawdowns": top_drawdown_episodes(episodes, limit=5),
        "drawdown_episode_count": len(episodes),
        "contributions": {
            "symbol": symbol,
            "industry": industry,
        },
    }


def reconcile_yearly(
    published_yearly: Sequence[Mapping[str, Any]],
    strategy_returns: Mapping[str, float],
    benchmark_returns: Mapping[str, float],
) -> None:
    computed = {
        str(row["period"]): row
        for row in period_summary(strategy_returns, benchmark_returns, frequency="annual")
    }
    expected_years = {str(row["year"]) for row in published_yearly}
    if set(computed) != expected_years:
        raise RuntimeError(
            "R658 yearly reconciliation year mismatch: "
            f"computed={sorted(computed)} published={sorted(expected_years)}"
        )
    fields = {
        "strategy_return": "strategy_return",
        "hs300_return": "benchmark_return",
        "excess_hs300": "excess",
    }
    for row in published_yearly:
        year = str(row["year"])
        for published_key, computed_key in fields.items():
            expected = float(row[published_key])
            actual = float(computed[year][computed_key])
            if not math.isclose(actual, expected, rel_tol=0.0, abs_tol=1e-8):
                raise RuntimeError(
                    "R658 yearly reconciliation mismatch: "
                    f"{year}.{published_key} expected={expected} actual={actual}"
                )


def _paths(root: Path | None = None) -> dict[str, Path]:
    project = Path(root or _project_root())
    research = project / "data" / "factor_research" / "research"
    return {
        "root": project,
        "data": project / "data",
        "research": research,
        "r657a_result": research / "r657a_k6_cash_quality_result.json",
        "r657a_markdown": research / "r657a_k6_cash_quality_result.md",
        "r657a_prereg": research / "r657a_k6_cash_quality_preregistration.json",
        "r657a_runner": project / "scripts" / "research_r657a_k6_cash_quality.py",
        "prereg": project / RESEARCH_PREREGISTRATION,
    }


def sha256_file(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def verify_sidecar(path: Path) -> str:
    path = Path(path)
    sidecar = path.with_name(path.name + ".sha256")
    if not path.is_file() or not sidecar.is_file():
        raise FileNotFoundError(f"R658 missing artifact or sidecar: {path.name}")
    parts = sidecar.read_text(encoding="ascii").strip().split()
    if len(parts) != 2 or parts[1] != path.name:
        raise ValueError(f"R658 malformed sidecar: {sidecar.name}")
    actual = sha256_file(path)
    if parts[0] != actual:
        raise RuntimeError(f"R658 sidecar hash mismatch: {path.name}")
    return actual


def load_source_binding(root: Path | None = None) -> dict[str, Any]:
    paths = _paths(root)
    r657a_hash = verify_sidecar(paths["r657a_result"])
    payload = json.loads(paths["r657a_result"].read_text(encoding="utf-8"))
    if payload.get("research_id") != "R657A":
        raise RuntimeError("R658 source is not R657A")
    if payload.get("research_type") != "diagnostic_simulation":
        raise RuntimeError("R658 source research type changed")
    outer = (payload.get("metrics") or {}).get("outer") or {}
    runs: dict[str, dict[str, Any]] = {}
    manifest_hashes: dict[str, str] = {}
    for plan in replay_plan():
        variant = plan["variant"]
        window = plan["window"]
        cost = plan["cost"]
        try:
            source = outer[variant][window][cost]
        except KeyError as exc:
            raise RuntimeError(
                f"R658 missing R657A source run: {variant}|{window}|{cost}"
            ) from exc
        expected_curve = str((source.get("metrics") or {}).get("comparison", {}).get("curve_sha256") or "")
        if len(expected_curve) != 64:
            raise RuntimeError(f"R658 source curve hash missing: {variant}|{window}|{cost}")
        manifest_path = str(source.get("manifest_path") or "")
        manifest_sha = str(source.get("manifest_sha256") or "")
        full_manifest = paths["data"] / manifest_path
        if not full_manifest.is_file():
            raise RuntimeError(f"R658 source manifest missing: {manifest_path}")
        actual_manifest_sha = sha256_file(full_manifest)
        if actual_manifest_sha != manifest_sha:
            raise RuntimeError(f"R658 source manifest hash mismatch: {manifest_path}")
        manifest = json.loads(full_manifest.read_text(encoding="utf-8"))
        if str(manifest.get("run_id")) != str(source.get("run_id")):
            raise RuntimeError(f"R658 source manifest run_id mismatch: {manifest_path}")
        formal = source.get("formal_evidence") or {}
        if (
            formal.get("persistence") != "saved"
            or formal.get("lookahead") != "passed"
            or formal.get("execution_timing") != "passed"
        ):
            raise RuntimeError(f"R658 source formal evidence failed: {manifest_path}")
        key = f"{variant}|{window}|{cost}"
        runs[key] = {
            **source,
            "variant": variant,
            "window": window,
            "cost": cost,
            "manifest_local_path": str(full_manifest.relative_to(paths["root"])),
            "curve_sha256": expected_curve,
        }
        manifest_hashes[key] = actual_manifest_sha
    if len(runs) != 6:
        raise RuntimeError("R658 source run count changed")
    return {
        "r657a_result": payload,
        "r657a_result_sha256": r657a_hash,
        "r657a_prereg_sha256": verify_sidecar(paths["r657a_prereg"]),
        "r657a_markdown_sha256": verify_sidecar(paths["r657a_markdown"]),
        "r657a_runner_sha256": sha256_file(paths["r657a_runner"]),
        "runs": runs,
        "manifest_hashes": manifest_hashes,
        "source_result_hashes": sorted({r657a_hash, *manifest_hashes.values()}),
    }


@cache
def _r657a() -> Any:
    path = _project_root() / "scripts" / "research_r657a_k6_cash_quality.py"
    if "research_r657a_k6_cash_quality" in sys.modules:
        return sys.modules["research_r657a_k6_cash_quality"]
    spec = importlib.util.spec_from_file_location(
        "research_r657a_k6_cash_quality", path
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["research_r657a_k6_cash_quality"] = module
    spec.loader.exec_module(module)
    return module


def _curve_sha256(curve: Sequence[Mapping[str, Any]]) -> str:
    return hashlib.sha256(
        json.dumps(list(curve), sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def _filter_returns(
    returns: Mapping[str, float], *, start: str, end: str
) -> dict[str, float]:
    start_date = date.fromisoformat(start)
    end_date = date.fromisoformat(end)
    output: dict[str, float] = {}
    for day, value in returns.items():
        current = date.fromisoformat(str(day)[:10])
        if start_date < current <= end_date:
            output[str(day)[:10]] = float(value)
    return output


def run_replays(
    root: Path | None = None,
    *,
    source_binding: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    root = Path(root or _project_root())
    source = dict(source_binding or load_source_binding(root))
    r657a = _r657a()
    print("R658: loading R657A prepared replay bindings", flush=True)
    binding = r657a._load_prepared_bindings(root)
    service = binding["service"]
    print("R658: loading frozen HS300 benchmark returns", flush=True)
    hs300 = r657a._r644()._r554()._load_hs300_returns(service)
    industries = dict((binding.get("runtime_fixed") or {}).get("industries") or {})
    if not industries:
        raise RuntimeError("R658 replay industry map is empty")
    replays: dict[str, dict[str, Any]] = {}
    for plan in replay_plan():
        variant = plan["variant"]
        window = plan["window"]
        cost = plan["cost"]
        key = f"{variant}|{window}|{cost}"
        published = source["runs"][key]
        print(f"R658: deterministic replay {key}", flush=True)
        prepared = binding["prepared_by_window"][window]
        config = r657a._build_replay_config(
            binding,
            prepared,
            score_field=r657a.SCORE_FIELDS[variant],
            start=date.fromisoformat(plan["start"]),
            end=date.fromisoformat(plan["end"]),
            cost=cost,
        )
        result = service.run(
            config,
            prepared=prepared,
            result_policy=r657a.BacktestResultPolicy(include_monte_carlo=False),
        )
        if result.error:
            raise RuntimeError(f"R658 replay error: {key}: {result.error}")
        trades = [
            trade if isinstance(trade, dict) else service._trade_to_dict(trade)
            for trade in result.trades
        ]
        stats = binding["p5"]._select_stats(result.stats)
        curve = list(result.equity_curve)
        curve_sha = _curve_sha256(curve)
        checks = validate_replay(
            source=published,
            curve_sha256=curve_sha,
            stats=stats,
            trade_count=len(trades),
        )
        expected_trades = int(float(stats.get("n_trades") or 0))
        if expected_trades != len(trades):
            raise RuntimeError(
                f"R658 replay n_trades mismatch: {key}: stats={expected_trades} trades={len(trades)}"
            )
        replays[key] = {
            "variant": variant,
            "window": window,
            "cost": cost,
            "start": plan["start"],
            "end": plan["end"],
            "curve": curve,
            "stats": stats,
            "trades": trades,
            "trade_count": len(trades),
            "curve_sha256": curve_sha,
            "replay_checks": checks,
            "source": {
                "run_id": published["run_id"],
                "manifest_path": published["manifest_path"],
                "manifest_sha256": published["manifest_sha256"],
                "formal_evidence": published["formal_evidence"],
                "curve_sha256": published["curve_sha256"],
                "trade_count": published["trade_count"],
                "stats": published["stats"],
                "metrics": published["metrics"],
            },
        }
    if len(replays) != 6:
        raise RuntimeError("R658 replay count changed")
    return {
        "replays": replays,
        "hs300": hs300,
        "industries": industries,
        "prepared_binding": {
            "input_hashes": binding.get("input_hashes") or {},
            "prepared_matrix": binding.get("prepared_matrix") or {},
            "runtime_code_binding": binding.get("runtime_code_binding") or {},
            "source_score_checks": binding.get("source_score_checks") or {},
        },
    }


def _performance_row(replay: Mapping[str, Any]) -> dict[str, Any]:
    stats = dict(replay["stats"])
    source = replay["source"]
    comparison = dict(source["metrics"]["comparison"])
    return {
        "total_return": stats.get("total_return"),
        "annual_return": stats.get("annual_return"),
        "max_drawdown": stats.get("max_drawdown"),
        "sharpe": stats.get("sharpe"),
        "sortino": stats.get("sortino"),
        "win_rate": stats.get("win_rate"),
        "profit_factor": stats.get("profit_factor"),
        "trade_count": int(replay["trade_count"]),
        "strategy_return": comparison.get("strategy_return"),
        "hs300_return": comparison.get("hs300_return"),
        "equal_weight_hs300_return": comparison.get("equal_weight_hs300_return"),
        "excess_hs300": comparison.get("excess_hs300"),
        "excess_equal_weight": comparison.get("excess_equal_weight"),
        "excess_hs300_annual": source["metrics"].get("excess_hs300_annual"),
        "excess_equal_weight_annual": source["metrics"].get(
            "excess_equal_weight_annual"
        ),
        "excess_sharpe": source["metrics"].get("excess_sharpe"),
        "curve_sha256": replay["curve_sha256"],
        "source_run_id": source["run_id"],
        "source_manifest_path": source["manifest_path"],
        "source_manifest_sha256": source["manifest_sha256"],
    }


def _delta(candidate: Mapping[str, Any], base: Mapping[str, Any], field: str) -> float | None:
    left = candidate.get(field)
    right = base.get(field)
    if not isinstance(left, (int, float)) or not isinstance(right, (int, float)):
        return None
    return _round(float(left) - float(right), 10)


def _delta_pp(candidate: Mapping[str, Any], base: Mapping[str, Any], field: str) -> float | None:
    value = _delta(candidate, base, field)
    return _round(value * 100.0, 6) if value is not None else None


def _concentration_delta(
    candidate: Mapping[str, Any], base: Mapping[str, Any], field: str
) -> float | None:
    left = candidate["contributions"]["symbol"]["concentration"].get(field)
    right = base["contributions"]["symbol"]["concentration"].get(field)
    if not isinstance(left, (int, float)) or not isinstance(right, (int, float)):
        return None
    return _round(float(left) - float(right), 10)


def _concentration_label(concentration: Mapping[str, Any]) -> str:
    top5 = concentration.get("top5_share")
    if not isinstance(top5, (int, float)):
        return "unavailable"
    if float(top5) >= 0.80:
        return "highly_concentrated"
    if float(top5) >= 0.60:
        return "moderately_concentrated"
    return "relatively_diffuse"


def build_attribution_from_replays(
    replays: Mapping[str, Mapping[str, Any]],
    *,
    source_binding: Mapping[str, Any],
    hs300_returns: Mapping[str, float],
    industry_by_symbol: Mapping[str, str],
) -> dict[str, Any]:
    profiles: dict[str, dict[str, Any]] = {}
    performance: dict[str, dict[str, Any]] = {
        variant: {} for variant in VARIANT_ORDER
    }
    replay_audit: dict[str, Any] = {}
    for variant in VARIANT_ORDER:
        profiles[variant] = {}
        for window in REPLAY_WINDOWS:
            key = f"{variant}|{window}|{REPLAY_COST}"
            replay = replays[key]
            benchmark = (
                dict(hs300_returns)
                if window == "full"
                else _filter_returns(
                    hs300_returns,
                    start=OUTER_WINDOWS[window]["start"],
                    end=OUTER_WINDOWS[window]["end"],
                )
            )
            profile = build_profile(
                replay,
                benchmark_returns=benchmark,
                industry_by_symbol=industry_by_symbol,
            )
            if window == "full":
                published = source_binding["runs"][key]
                reconcile_yearly(
                    published["metrics"]["comparison"]["yearly"],
                    curve_returns(replay["curve"]),
                    hs300_returns,
                )
                annual_rows = profile["periods"]["annual"]
                expected_yearly = {
                    str(row["year"]): row
                    for row in published["metrics"]["comparison"]["yearly"]
                }
                for row in annual_rows:
                    expected = expected_yearly[str(row["period"])]
                    if not math.isclose(
                        float(row["strategy_return"]),
                        float(expected["strategy_return"]),
                        rel_tol=0.0,
                        abs_tol=1e-8,
                    ):
                        raise RuntimeError("R658 annual profile reconciliation mismatch")
            profiles[variant][window] = profile
            performance[variant][window] = _performance_row(replay)
            replay_audit[key] = {
                **dict(replay["replay_checks"]),
                "curve_sha256": replay["curve_sha256"],
                "stats": dict(replay["stats"]),
                "trade_count": int(replay["trade_count"]),
                "run_id": replay["source"]["run_id"],
                "manifest_path": replay["source"]["manifest_path"],
                "manifest_sha256": replay["source"]["manifest_sha256"],
            }
    comparisons: dict[str, Any] = {}
    for window in REPLAY_WINDOWS:
        base = profiles["base_k6"][window]
        comparisons[window] = {}
        for variant in VARIANT_ORDER[1:]:
            candidate = profiles[variant][window]
            comparisons[window][variant] = {
                "vs": "base_k6",
                "annual_return_delta_pp": _delta_pp(
                    performance[variant][window],
                    performance["base_k6"][window],
                    "annual_return",
                ),
                "total_return_delta_pp": _delta_pp(
                    performance[variant][window],
                    performance["base_k6"][window],
                    "total_return",
                ),
                "excess_hs300_delta_pp": _delta_pp(
                    performance[variant][window],
                    performance["base_k6"][window],
                    "excess_hs300",
                ),
                "mdd_worsening_pp": (
                    _round(
                        (
                            abs(float(performance[variant][window]["max_drawdown"]))
                            - abs(float(performance["base_k6"][window]["max_drawdown"]))
                        )
                        * 100.0,
                        6,
                    )
                    if isinstance(performance[variant][window].get("max_drawdown"), (int, float))
                    and isinstance(performance["base_k6"][window].get("max_drawdown"), (int, float))
                    else None
                ),
                "symbol_top1_share_delta": _concentration_delta(
                    candidate, base, "top1_share"
                ),
                "symbol_top5_share_delta": _concentration_delta(
                    candidate, base, "top5_share"
                ),
                "symbol_hhi_delta": _concentration_delta(candidate, base, "hhi"),
            }
    k6 = "k6_cq_w0p25"
    k7 = "k7_cq_w0p25"
    cash_quality_comparison = {
        window: {
            "k6_cash_quality_w0p25": performance[k6][window],
            "k7_cash_quality_w0p25": performance[k7][window],
            "base_k6": performance["base_k6"][window],
            "k7_minus_k6": {
                "annual_return_delta_pp": _delta_pp(
                    performance[k7][window], performance[k6][window], "annual_return"
                ),
                "excess_hs300_delta_pp": _delta_pp(
                    performance[k7][window], performance[k6][window], "excess_hs300"
                ),
                "mdd_delta_pp": _delta_pp(
                    performance[k7][window], performance[k6][window], "max_drawdown"
                ),
                "trade_count_delta": int(performance[k7][window]["trade_count"])
                - int(performance[k6][window]["trade_count"]),
                "symbol_top1_share_delta": _concentration_delta(
                    profiles[k7][window], profiles[k6][window], "top1_share"
                ),
                "symbol_top5_share_delta": _concentration_delta(
                    profiles[k7][window], profiles[k6][window], "top5_share"
                ),
                "symbol_hhi_delta": _concentration_delta(
                    profiles[k7][window], profiles[k6][window], "hhi"
                ),
            },
        }
        for window in REPLAY_WINDOWS
    }
    statements: list[str] = []
    for window in REPLAY_WINDOWS:
        for variant in VARIANT_ORDER[1:]:
            perf = performance[variant][window]
            base = performance["base_k6"][window]
            conc = profiles[variant][window]["contributions"]["symbol"]["concentration"]
            statements.append(
                f"{VARIANT_LABELS[variant]} {window}: annual_return={float(perf['annual_return']):.4f}, "
                f"delta_vs_base={(_delta_pp(perf, base, 'annual_return') or 0.0):+.2f}pp, "
                f"excess_hs300={float(perf['excess_hs300']):.4f}, "
                f"MDD={float(perf['max_drawdown']):.4f}, "
                f"symbol_top1={float(conc['top1_share'] or 0.0):.4f}, "
                f"symbol_top5={float(conc['top5_share'] or 0.0):.4f}, "
                f"symbol_hhi={float(conc['hhi'] or 0.0):.4f}, "
                f"concentration={_concentration_label(conc)}."
            )
    return {
        "profiles": profiles,
        "performance": performance,
        "comparisons": comparisons,
        "cash_quality_comparison": cash_quality_comparison,
        "replay_audit": replay_audit,
        "conclusion_statements": statements,
        "gate_results": {
            "all_replays_exact": all(
                row["curve_sha_match"]
                and row["stats_match"]
                and row["trade_count_match"]
                for row in replay_audit.values()
            ),
            "replay_count": len(replay_audit),
            "source_manifest_count": len(source_binding["runs"]),
            "annual_reconciliation_passed": True,
            "new_backtests_executed": 0,
            "new_run_ids_created": 0,
            "reselect_performed": False,
            "factor_promoted": False,
            "active_version": None,
        },
    }


def standard_validation_declaration() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "suite_version": "v1",
        "gbm": {
            "required": False,
            "status": "not_applicable",
            "reason": "只读派生归因，不产生新的组合路径或交易收益；回放仅校验已发布曲线。",
        },
        "parameter_mc": {
            "required": False,
            "status": "not_applicable",
            "reason": "不搜索、不重采样、不重新选参；变体、窗口和成本已由 R657A 冻结。",
        },
        "artifacts": [],
    }


def known_limits() -> list[str]:
    return [
        "R658 是 derived_analysis_only，不是 project_formal、策略准入或前向 OOS。",
        "固定当前 283 只 HS300 成分池存在幸存者偏差；historical_pit_claim=false。",
        "只对 base_k6、K6 cash-quality 0.25、K7 cash-quality 0.25 的 full/validation 2x 各做一次内存 replay；不覆盖 train/recent 或 3x/5x。",
        "replay 不写 backtest manifest、不创建 run_id；仅当 curve_sha256、stats、trade_count 三项与 R657A 发布值完全一致后才进入归因。",
        "symbol/行业贡献按 replay trade 的 pnl_amount 聚合；集中度 top1/top5/HHI 使用正净值贡献归一化，损失项保留在净贡献表中，不用于正贡献分母。",
        "收益、超额和回撤均来自冻结曲线与本地 HS300 日收益；月度/季度为区间内日收益复利，周期 MDD 为周期内净值回撤。",
        "回撤 episode 的峰值到谷值为 drawdown 区间；恢复天数同时给出交易日和自然日，未恢复则 recovery_date=null。",
        "结论只解释收益集中和风险补偿，不重新选参、不晋升、不改变 R657A selected variant。",
        "不生成 active version、订单、纸面目标、生产启用、联网采集或定时任务。",
    ]


def negative_knowledge() -> list[str]:
    return [
        "R658 replay is non-evidence and cannot be cited as a new formal backtest.",
        "Concentration and drawdown attribution describe realized frozen paths only; they do not establish a causal factor edge.",
        "K6/K7 cash-quality differences are diagnostic comparisons; no reselection or promotion is performed.",
        "Trade-level contributions depend on replay trade objects and are diagnostic, not order-level production evidence.",
    ]


def _eight_hex(value: Any) -> bool:
    text = str(value or "")
    return len(text) == 64 and all(char in "0123456789abcdef" for char in text)


def preregistration_input_hashes(source_binding: Mapping[str, Any]) -> dict[str, str]:
    paths = _paths()
    result = source_binding["r657a_result"]
    prepared = ((result.get("metrics") or {}).get("prepared_binding") or {})
    snapshot = prepared.get("snapshot_binding") or {}
    helper = (result.get("metrics") or {}).get("helper_binding") or {}
    source_artifacts = (result.get("metrics") or {}).get("source_artifact_binding") or {}
    values: dict[str, Any] = {
        "r657a_result_sha256": source_binding["r657a_result_sha256"],
        "r657a_markdown_sha256": source_binding["r657a_markdown_sha256"],
        "r657a_preregistration_sha256": source_binding["r657a_prereg_sha256"],
        "r657a_runner_sha256": source_binding["r657a_runner_sha256"],
        "r657a_score_fingerprint": prepared.get("score_fingerprint"),
        "r657a_kline_daily_enriched_full": (
            snapshot.get("kline_daily_enriched_full") or {}
        ).get("sha256"),
        "r657a_matrix_file_sha256": (
            snapshot.get("matrix_generation") or {}
        ).get("file_sha256"),
        "r657a_current_members_sha256": (
            snapshot.get("current_members") or {}
        ).get("sha256"),
        "r657a_selected_symbols_sha256": snapshot.get("selected_symbols_sha256"),
        "r657a_industry_sha256": snapshot.get("industry_sha256"),
        "r657a_membership_sha256": snapshot.get("membership_sha256"),
        "r657a_confirmed_pairs_sha256": snapshot.get("confirmed_pairs_sha256"),
        "r657a_helper_combined_sha256": helper.get("combined_sha256"),
    }
    for window, item in (snapshot.get("kline_daily_enriched_windows") or {}).items():
        values[f"r657a_kline_window_{window}_sha256"] = (item or {}).get("sha256")
    for name, item in source_artifacts.items():
        for field in ("result_sha256", "preregistration_sha256", "runner_sha256"):
            if isinstance(item, dict) and item.get(field):
                values[f"{name}_{field}"] = item[field]
    for key, manifest_hash in source_binding["manifest_hashes"].items():
        safe = key.replace("|", "_")
        values[f"manifest_{safe}_sha256"] = manifest_hash
    output = {key: str(value) for key, value in values.items() if _eight_hex(value)}
    if len(output) != len(values):
        missing = sorted(set(values) - set(output))
        raise RuntimeError(f"R658 preregistration hash binding incomplete: {missing}")
    return output


def _write_immutable(path: Path, raw: bytes) -> None:
    path = Path(path)
    sidecar = path.with_name(path.name + ".sha256")
    if path.exists() or sidecar.exists():
        raise FileExistsError(f"R658 immutable artifact already exists: {path.name}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    sidecar.write_text(
        f"{hashlib.sha256(raw).hexdigest()}  {path.name}\n", encoding="ascii"
    )


def preregistration_payload(
    root: Path | None = None,
    *,
    source_binding: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    root = Path(root or _project_root())
    source = dict(source_binding or load_source_binding(root))
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": (
            "R657A 的两个高收益候选相对 base_k6 的收益，来自普遍选股改善，"
            "还是集中在少数交易/行业并以更深回撤换取？"
        ),
        "hypothesis": (
            "若候选的增量收益主要来自少数 symbol 或行业，且全窗/validation "
            "回撤更深、恢复更慢，则其高收益属于集中度风险补偿而非可晋升的稳定增量。"
        ),
        "study_scope": "research_only",
        "runner": RUNNER,
        "runner_sha256": sha256_file(Path(__file__).resolve()),
        "data_source": "project_historical_frozen_r657a_results",
        "input_hashes": preregistration_input_hashes(source),
        "parameters": {
            "analysis_methods": {
                "period_returns": "区间内 strategy/HS300 日收益各自复利；excess = strategy_return - hs300_return。",
                "period_mdd": "每期从 1.0 重新起算，按期内日收益净值路径计算峰谷最大回撤。",
                "drawdown_episode": "从净值新高开始，到下一次恢复到该高点结束；记录 peak、trough、recovery、交易日和自然日恢复天数。",
                "trade_contribution": "按 replay trade.pnl_amount 聚合 symbol 与行业净贡献；top1/top5/HHI 仅使用正净贡献归一化。",
                "cash_quality_comparison": "K6 cash-quality 0.25 对 base_k6、K7 cash-quality 0.25 对 base_k6，以及 K7 对 K6 的描述性差分。",
            },
            "replay_contract": {
                "replay_count": 6,
                "variants": list(VARIANT_ORDER),
                "windows": list(REPLAY_WINDOWS),
                "cost": REPLAY_COST,
                "curve_sha256_required": True,
                "stats_required": True,
                "trade_count_required": True,
                "new_backtests": 0,
                "new_run_ids": 0,
            },
            "variants": VARIANTS,
            "windows": OUTER_WINDOWS,
            "source": {
                "r657a_result": "data/factor_research/research/r657a_k6_cash_quality_result.json",
                "r657a_preregistration": "data/factor_research/research/r657a_k6_cash_quality_preregistration.json",
                "r657a_runner": "scripts/research_r657a_k6_cash_quality.py",
            },
            "conclusion_policy": "return_concentration_and_risk_compensation_only",
            "standard_validation": standard_validation_declaration(),
        },
        "sample": {
            "start": OUTER_WINDOWS["full"]["start"],
            "end": OUTER_WINDOWS["full"]["end"],
            "replay_count": 6,
            "windows": list(REPLAY_WINDOWS),
        },
        "execution": {
            "matching": "open_t+1",
            "cost_multiplier": 2.0,
            "cost_stress_multiplier": None,
            "cost_warning_multiplier": None,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "synthetic_model": None,
        "gates": {
            "source_hashes_verified": True,
            "replay_count": 6,
            "all_curve_hashes_match": True,
            "all_stats_match": True,
            "all_trade_counts_match": True,
            "annual_reconciliation_required": True,
            "diagnostic_only": True,
            "reselect_performed": False,
            "factor_promoted": False,
            "output_policy_safe": True,
        },
        "falsification_checks": [
            "R657A result/prereg/markdown/runner 或任一 six manifest hash 不一致，则 fail-closed。",
            "六条 replay 任一 curve_sha256、stats 或 trade_count 不等于 R657A 冻结值，则 fail-closed。",
            "replay 的 stats.n_trades 与 trades 数量不一致，则 fail-closed。",
            "full-window yearly 策略/HS300/超额无法与 R657A metrics.comparison.yearly 对账，则 fail-closed。",
            "trade 缺少 pnl_amount 或 symbol 时，贡献聚合 fail-closed。",
            "结论出现重新选参、晋升、active version、订单或纸面目标，则 gate fail。",
        ],
        "output_policy": output_policy(),
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }


def freeze_preregistration(root: Path | None = None) -> Path:
    from app.factor_research.research_contract import ResearchPreregistration

    root = Path(root or _project_root())
    path = _paths(root)["prereg"]
    payload = preregistration_payload(root)
    prereg = ResearchPreregistration.model_validate(payload)
    raw = (
        json.dumps(
            prereg.model_dump(mode="json"),
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
        + "\n"
    ).encode("utf-8")
    _write_immutable(path, raw)
    return path


def _fmt_pct(value: Any) -> str:
    return "n/a" if value is None else f"{float(value):.2%}"


def _fmt_pp(value: Any) -> str:
    return "n/a" if value is None else f"{float(value):+.2f}pp"


def _fmt_num(value: Any, digits: int = 3) -> str:
    return "n/a" if value is None else f"{float(value):.{digits}f}"


def render_markdown(payload: Mapping[str, Any]) -> str:
    metrics = payload["metrics"]
    performance = metrics["performance"]
    profiles = metrics["profiles"]
    lines = [
        "# R658 R657A 高收益候选只读归因",
        "",
        "> 研究类型：`derived_analysis_only`；仅读取 R657A result/manifests，"
        "六条 2x 曲线为确定性非证据 replay。",
        "> `active_version=null`，不生成订单、纸面目标或生产启用。",
        "",
        "## 结论",
        "",
    ]
    lines.extend(f"- {item}" for item in metrics["conclusion_statements"])
    lines += [
        "- 以上只描述已实现冻结路径的收益集中与风险补偿；未重新选参、未晋升候选、"
        "未改变 R657A selected variant。",
        "",
        "## Replay 严格核对",
        "",
        "| variant | window | run_id | curve_sha256 | stats | trade_count |",
        "|---|---|---|---|:---:|---:|",
    ]
    for key, row in metrics["replay_audit"].items():
        variant, window, _cost = key.split("|")
        lines.append(
            f"| `{variant}` | {window} | `{row['run_id']}` | `{row['curve_sha256'][:12]}…` | "
            f"`{row['stats_match']}` | {row['trade_count']} |"
        )
    lines += [
        "",
        "## K6 vs K7 cash0.25、base 对照",
        "",
        "| variant | window | 年化收益 | 总收益 | HS300 超额 | MDD | Sharpe | trades | symbol top1 | top5 | HHI |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for variant in VARIANT_ORDER:
        for window in REPLAY_WINDOWS:
            perf = performance[variant][window]
            conc = profiles[variant][window]["contributions"]["symbol"]["concentration"]
            lines.append(
                f"| `{variant}` | {window} | {_fmt_pct(perf['annual_return'])} | "
                f"{_fmt_pct(perf['total_return'])} | {_fmt_pct(perf['excess_hs300'])} | "
                f"{_fmt_pct(perf['max_drawdown'])} | {_fmt_num(perf['sharpe'])} | "
                f"{perf['trade_count']} | {_fmt_pct(conc['top1_share'])} | "
                f"{_fmt_pct(conc['top5_share'])} | {_fmt_num(conc['hhi'], 4)} |"
            )
    lines += [
        "",
        "### 相对 base_k6 与 K7-vs-K6 差分",
        "",
        "| comparison | window | annual Δ | excess Δ | MDD 变化 | symbol top1 Δ | top5 Δ | HHI Δ |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for window in REPLAY_WINDOWS:
        for variant in VARIANT_ORDER[1:]:
            row = metrics["comparisons"][window][variant]
            lines.append(
                f"| `{variant}` vs base | {window} | {_fmt_pp(row['annual_return_delta_pp'])} | "
                f"{_fmt_pp(row['excess_hs300_delta_pp'])} | {_fmt_pp(row['mdd_worsening_pp'])} | "
                f"{_fmt_pct(row['symbol_top1_share_delta'])} | "
                f"{_fmt_pct(row['symbol_top5_share_delta'])} | "
                f"{_fmt_num(row['symbol_hhi_delta'], 4)} |"
            )
        cq = metrics["cash_quality_comparison"][window]["k7_minus_k6"]
        lines.append(
            f"| K7 cq0.25 vs K6 cq0.25 | {window} | {_fmt_pp(cq['annual_return_delta_pp'])} | "
            f"{_fmt_pp(cq['excess_hs300_delta_pp'])} | {_fmt_pp(cq['mdd_delta_pp'])} | "
            f"{_fmt_pct(cq['symbol_top1_share_delta'])} | "
            f"{_fmt_pct(cq['symbol_top5_share_delta'])} | "
            f"{_fmt_num(cq['symbol_hhi_delta'], 4)} |"
        )
    lines += [
        "",
        "## 全窗逐年表现",
        "",
        "| variant | year | strategy | HS300 | excess | strategy MDD | HS300 MDD |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for variant in VARIANT_ORDER:
        for row in profiles[variant]["full"]["periods"]["annual"]:
            lines.append(
                f"| `{variant}` | {row['period']} | {_fmt_pct(row['strategy_return'])} | "
                f"{_fmt_pct(row['benchmark_return'])} | {_fmt_pct(row['excess'])} | "
                f"{_fmt_pct(row['strategy_mdd'])} | {_fmt_pct(row['benchmark_mdd'])} |"
            )
    lines += [
        "",
        "## 全窗逐季度表现",
        "",
        "| variant | quarter | strategy | HS300 | excess | strategy MDD |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for variant in VARIANT_ORDER:
        for row in profiles[variant]["full"]["periods"]["quarterly"]:
            lines.append(
                f"| `{variant}` | {row['period']} | {_fmt_pct(row['strategy_return'])} | "
                f"{_fmt_pct(row['benchmark_return'])} | {_fmt_pct(row['excess'])} | "
                f"{_fmt_pct(row['strategy_mdd'])} |"
            )
    lines += [
        "",
        "## 全窗逐月表现",
        "",
        "| variant | month | strategy | HS300 | excess | strategy MDD |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for variant in VARIANT_ORDER:
        for row in profiles[variant]["full"]["periods"]["monthly"]:
            lines.append(
                f"| `{variant}` | {row['period']} | {_fmt_pct(row['strategy_return'])} | "
                f"{_fmt_pct(row['benchmark_return'])} | {_fmt_pct(row['excess'])} | "
                f"{_fmt_pct(row['strategy_mdd'])} |"
            )
    lines += [
        "",
        "## 2025 validation 月度表现",
        "",
        "| variant | month | strategy | HS300 | excess | strategy MDD | obs |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for variant in VARIANT_ORDER:
        for row in profiles[variant]["validation"]["periods"]["monthly"]:
            lines.append(
                f"| `{variant}` | {row['period']} | {_fmt_pct(row['strategy_return'])} | "
                f"{_fmt_pct(row['benchmark_return'])} | {_fmt_pct(row['excess'])} | "
                f"{_fmt_pct(row['strategy_mdd'])} | {row['observations']} |"
            )
    lines += [
        "",
        "## 最大回撤 episodes",
        "",
        "| variant | window | rank | peak | trough | recovery | MDD | 交易日到谷 | 交易日恢复 | 自然日恢复 |",
        "|---|---|---:|---|---|---|---:|---:|---:|---:|",
    ]
    for variant in VARIANT_ORDER:
        for window in REPLAY_WINDOWS:
            for rank, row in enumerate(profiles[variant][window]["drawdowns"], start=1):
                lines.append(
                    f"| `{variant}` | {window} | {rank} | {row['peak_date']} | "
                    f"{row['trough_date']} | {row['recovery_date'] or '未恢复'} | "
                    f"{_fmt_pct(row['max_drawdown'])} | {row['trading_days_to_trough']} | "
                    f"{row['trading_days_to_recovery'] if row['trading_days_to_recovery'] is not None else 'n/a'} | "
                    f"{row['calendar_days_to_recovery'] if row['calendar_days_to_recovery'] is not None else 'n/a'} |"
                )
    lines += [
        "",
        "## 交易贡献集中度",
        "",
        "| variant | window | dimension | top1 | top5 | HHI | contributors |",
        "|---|---|---|---:|---:|---:|---:|",
    ]
    for variant in VARIANT_ORDER:
        for window in REPLAY_WINDOWS:
            for dimension in ("symbol", "industry"):
                conc = profiles[variant][window]["contributions"][dimension][
                    "concentration"
                ]
                lines.append(
                    f"| `{variant}` | {window} | {dimension} | {_fmt_pct(conc['top1_share'])} | "
                    f"{_fmt_pct(conc['top5_share'])} | {_fmt_num(conc['hhi'], 4)} | "
                    f"{conc['positive_contributors']} |"
                )
    lines += [
        "",
        "### 正贡献 top5（按净 pnl_amount）",
        "",
        "| variant | window | dimension | rank | key | display | net pnl | trades | win rate |",
        "|---|---|---|---:|---|---|---:|---:|---:|",
    ]
    for variant in VARIANT_ORDER:
        for window in REPLAY_WINDOWS:
            for dimension in ("symbol", "industry"):
                rows = profiles[variant][window]["contributions"][dimension]["rows"][:5]
                for rank, row in enumerate(rows, start=1):
                    lines.append(
                        f"| `{variant}` | {window} | {dimension} | {rank} | `{row['key']}` | "
                        f"{row['display']} | {row['net_pnl']:.2f} | {row['trade_count']} | "
                        f"{_fmt_pct(row['win_rate'])} |"
                    )
    lines += [
        "",
        "## Gate、限制与边界",
        "",
        f"- Gate：`{json.dumps(metrics['gate_results'], ensure_ascii=False, sort_keys=True)}`",
        f"- Replay：`6/6` 精确匹配 curve_sha256、stats、trade_count。",
        "- 新正式回测：`0`；新 run_id：`0`；重新选参：`False`。",
        "",
        "### 已知限制",
        "",
    ]
    lines.extend(f"- {item}" for item in payload["known_limits"])
    lines += ["", "### 负知识", ""]
    lines.extend(f"- {item}" for item in payload["negative_knowledge"])
    lines += ["", f"- 生成时间：`{payload['generated_at']}`", ""]
    return "\n".join(lines)


def _current_prereg_inputs(root: Path) -> dict[str, str]:
    return preregistration_input_hashes(load_source_binding(root))


def build_result_payload(
    root: Path,
    *,
    source_binding: Mapping[str, Any],
    replay_bundle: Mapping[str, Any],
    preregistration_sha256: str,
) -> dict[str, Any]:
    attribution = build_attribution_from_replays(
        replay_bundle["replays"],
        source_binding=source_binding,
        hs300_returns=replay_bundle["hs300"],
        industry_by_symbol=replay_bundle["industries"],
    )
    generated_at = datetime.now().astimezone().isoformat(timespec="seconds")
    metrics = {
        "standard_validation": standard_validation_declaration(),
        "replay_audit": attribution["replay_audit"],
        "performance": attribution["performance"],
        "comparisons": attribution["comparisons"],
        "cash_quality_comparison": attribution["cash_quality_comparison"],
        "profiles": attribution["profiles"],
        "conclusion_statements": attribution["conclusion_statements"],
        "gate_results": attribution["gate_results"],
        "prepared_replay_binding": replay_bundle["prepared_binding"],
    }
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "runner": RUNNER,
        "runner_sha256": sha256_file(Path(__file__).resolve()),
        "preregistration_sha256": preregistration_sha256,
        "generated_at": generated_at,
        "conclusion": "diagnostic_only",
        "gate_results": attribution["gate_results"],
        "metrics": metrics,
        "source_result_hashes": source_binding["source_result_hashes"],
        "formal_evidence": None,
        "known_limits": known_limits(),
        "negative_knowledge": negative_knowledge(),
        "output_policy": output_policy(),
    }


def _publish_with_retry(
    root: Path,
    *,
    result: Any,
    markdown: str,
) -> Any:
    import time

    from app.factor_research.locking import FileLockUnavailableError
    from app.factor_research.research_contract import publish_research_artifacts

    paths = _paths(root)
    for attempt in range(10):
        try:
            return publish_research_artifacts(
                paths["data"],
                preregistration_path=paths["prereg"],
                result=result,
                markdown=markdown,
                operation="r658_high_return_attribution_published",
            )
        except FileLockUnavailableError:
            if attempt == 9:
                raise
            delay = min(30, 5 * (attempt + 1))
            print(
                f"R658: research ledger lock busy; retry {attempt + 2}/10 in {delay}s",
                file=sys.stderr,
                flush=True,
            )
            time.sleep(delay)
    raise RuntimeError("unreachable")


def run_study(root: Path | None = None) -> dict[str, Any]:
    from app.factor_research.research_contract import (
        ResearchPreregistration,
        ResearchResultEnvelope,
    )

    root = Path(root or _project_root())
    paths = _paths(root)
    prereg_hash = verify_sidecar(paths["prereg"])
    prereg = ResearchPreregistration.model_validate_json(paths["prereg"].read_bytes())
    if prereg.research_id != RESEARCH_ID or prereg.research_type != RESEARCH_TYPE:
        raise RuntimeError("R658 preregistration identity changed")
    if prereg.runner_sha256 != sha256_file(Path(__file__).resolve()):
        raise RuntimeError("R658 runner hash changed after preregistration")
    if prereg.input_hashes != _current_prereg_inputs(root):
        raise RuntimeError("R658 preregistration input hashes changed")
    source_binding = load_source_binding(root)
    replay_bundle = run_replays(root, source_binding=source_binding)
    payload = build_result_payload(
        root,
        source_binding=source_binding,
        replay_bundle=replay_bundle,
        preregistration_sha256=prereg_hash,
    )
    result = ResearchResultEnvelope.model_validate(payload)
    markdown = render_markdown(payload)
    published = _publish_with_retry(root, result=result, markdown=markdown)
    return {
        **payload,
        "published": {
            "result_path": str(published.result_path.relative_to(root)),
            "result_sha256": published.result_sha256,
            "markdown_path": str(published.markdown_path.relative_to(root)),
            "markdown_sha256": published.markdown_sha256,
            "ledger_record_id": published.ledger_record_id,
            "created": published.created,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--status", action="store_true")
    args = parser.parse_args()
    root = _project_root()
    paths = _paths(root)
    if args.freeze_preregistration:
        path = freeze_preregistration(root)
        print(
            json.dumps(
                {
                    "research_id": RESEARCH_ID,
                    "preregistration": str(path.relative_to(root)),
                    "preregistration_sha256": verify_sidecar(path),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    if args.status:
        state = {
            "research_id": RESEARCH_ID,
            "preregistration_exists": paths["prereg"].is_file(),
            "result_exists": (paths["research"] / "r658_high_return_attribution_result.json").is_file(),
            "active_version": None,
            "orders_generated": False,
        }
        if state["preregistration_exists"]:
            state["preregistration_sha256"] = verify_sidecar(paths["prereg"])
        print(json.dumps(state, ensure_ascii=False, indent=2))
        return 0
    if not args.run:
        parser.error("choose --freeze-preregistration, --run, or --status")
    payload = run_study(root)
    print(
        json.dumps(
            {
                "research_id": RESEARCH_ID,
                "conclusion": payload["conclusion"],
                "replay_count": payload["gate_results"]["replay_count"],
                "all_replays_exact": payload["gate_results"]["all_replays_exact"],
                "published": payload["published"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
