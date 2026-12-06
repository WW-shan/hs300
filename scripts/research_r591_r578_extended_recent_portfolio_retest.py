#!/usr/bin/env python3
"""R591: R578 conditional_equal extended recent portfolio retest.

This is a diagnostic portfolio simulation, not project-formal evidence.  It
reuses R578's frozen score construction and execution helpers, extends the
recent window from 2026-11-05 to 2026-12-02, and reports whether the portfolio
still has positive excess return versus HS300 after R588's IC-level failure.

The R526 PIT membership ends at 2026-11-05.  Dates after that use the same
current_members.json extension convention as R588; that extension is explicitly
non-PIT and is never used for selection.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import statistics
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

from app.factor_research.research_contract import (  # noqa: E402
    ResearchPreregistration,
    ResearchResultEnvelope,
    publish_research_artifacts,
)
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
)

RESEARCH_ID = "R591"
RESEARCH_TYPE = "diagnostic_simulation"
RESEARCH_CLASSIFICATION = "diagnostic_custom_simulation"
RUNNER = "scripts/research_r591_r578_extended_recent_portfolio_retest.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r591_r578_extended_recent_portfolio_retest_preregistration.json"
)

DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = RESEARCH / "r591_r578_extended_recent_portfolio_retest_result.json"
MARKDOWN = RESEARCH / "r591_r578_extended_recent_portfolio_retest_result.md"

V3_ID = "alt_hs300_v3_2026_12_02"
V3_TIMESERIES = DATA / "ext_data" / V3_ID / "timeseries"
KLINE = DATA / "kline_daily_enriched"
MEMBERSHIP = RESEARCH / "r526_unified_pit_bundle_window" / "daily_snapshots.parquet"
INDUSTRY = RESEARCH / "r526_unified_pit_bundle_window" / "industry_history.parquet"
CURRENT_MEMBERS = DATA / "hs300" / "current_members.json"

R578_RESULT = RESEARCH / "r578_macro_gated_portfolio_result.json"
R578_PREREG = RESEARCH / "r578_macro_gated_portfolio_preregistration.json"
R578_RUNNER = ROOT / "scripts" / "research_r578_macro_gated_portfolio.py"
R588_RESULT = RESEARCH / "r588_r577a_window_extension_retest_result.json"
R588_PREREG = RESEARCH / "r588_r577a_window_extension_retest_preregistration.json"
R588_RUNNER = ROOT / "scripts" / "research_r588_r577a_window_extension_retest.py"
R547_RUNNER = ROOT / "scripts" / "research_r547_incremental_factor_screen.py"
R581_RUNNER = ROOT / "scripts" / "research_r581_untested_factor_screen.py"
R542_RUNNER = ROOT / "scripts" / "research_r542_recent_failure_attribution.py"
R545_RUNNER = ROOT / "scripts" / "research_r545_stable7_risk_budget.py"
R554_RUNNER = ROOT / "scripts" / "research_r554_industry_neutral_confirmation.py"
R533_RUNNER = ROOT / "scripts" / "research_r533_core_formal_portfolio.py"
R530_RUNNER = ROOT / "scripts" / "research_r530_unified_factor_library_mc.py"
R576_RESULT = RESEARCH / "r576_macro_conditional_ic_result.json"
R577_RESULT = RESEARCH / "r577_macro_conditional_confirmation_result.json"
R577A_RESULT = RESEARCH / "r577a_pair_level_gate_amendment_result.json"

ORIGINAL_END = date(2026, 11, 5)
EXTENDED_END = date(2026, 12, 2)
RECENT_START = date(2025, 10, 14)
TRAIN_START = date(2022, 5, 5)
TRAIN_END = date(2024, 12, 31)
VALIDATION_START = date(2025, 1, 1)
VALIDATION_END = date(2025, 10, 13)
EXPECTED_EXTENSION_SESSIONS = 19
COSTS = ("2x", "3x")
PRIMARY_COST = "2x"
STRESS_COST = "3x"
R578_EXCESS_SHARPE_MIN = 0.4
R578_PUBLISHED_EXCESS_SHARPE = 0.85304684
R578_PUBLISHED_RECENT_ANNUAL_EXCESS = 0.10757776
R578_PUBLISHED_RECENT_TOTAL_EXCESS = 0.1102755


def _load_module(name: str) -> Any:
    path = ROOT / "scripts" / f"{name}.py"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


R578 = _load_module("research_r578_macro_gated_portfolio")
R588 = _load_module("research_r588_r577a_window_extension_retest")
R547 = _load_module("research_r547_incremental_factor_screen")
R530 = _load_module("research_r530_unified_factor_library_mc")
R542 = _load_module("research_r542_recent_failure_attribution")
R554 = _load_module("research_r554_industry_neutral_confirmation")


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _tree_hash(root: Path) -> str:
    digest = hashlib.sha256()
    paths = sorted(Path(root).glob("date=*/part.parquet"))
    if not paths:
        raise FileNotFoundError(root)
    for path in paths:
        digest.update(path.relative_to(root).as_posix().encode())
        digest.update(b"\0")
        with path.open("rb") as stream:
            while chunk := stream.read(1024 * 1024):
                digest.update(chunk)
        digest.update(b"\0")
    return digest.hexdigest()


def verify_sidecar(path: Path) -> str:
    path = Path(path)
    side = path.with_name(path.name + ".sha256")
    if not path.is_file() or not side.is_file():
        raise FileNotFoundError(path)
    parts = side.read_text(encoding="ascii").strip().split()
    if len(parts) != 2 or parts[1] != path.name or parts[0] != sha256(path):
        raise RuntimeError(f"invalid sidecar: {path}")
    return parts[0]


def _write_immutable(path: Path, raw: bytes) -> None:
    path = Path(path)
    if path.exists() or path.with_name(path.name + ".sha256").exists():
        raise FileExistsError(f"immutable artifact exists: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
    path.with_name(path.name + ".sha256").write_text(
        f"{hashlib.sha256(raw).hexdigest()}  {path.name}\n", encoding="ascii"
    )


def _input_paths() -> dict[str, Path]:
    return {
        "r578_result": R578_RESULT,
        "r578_preregistration": R578_PREREG,
        "r578_runner": R578_RUNNER,
        "r588_result": R588_RESULT,
        "r588_preregistration": R588_PREREG,
        "r588_runner": R588_RUNNER,
        "r547_runner": R547_RUNNER,
        "r581_runner": R581_RUNNER,
        "r542_runner": R542_RUNNER,
        "r545_runner": R545_RUNNER,
        "r554_runner": R554_RUNNER,
        "r533_runner": R533_RUNNER,
        "r530_runner": R530_RUNNER,
        "r576_result": R576_RESULT,
        "r577_result": R577_RESULT,
        "r577a_result": R577A_RESULT,
        "membership": MEMBERSHIP,
        "industry": INDUSTRY,
        "current_members": CURRENT_MEMBERS,
    }


def _input_hashes() -> dict[str, str]:
    hashes = {name: sha256(path) for name, path in _input_paths().items()}
    hashes["v3_timeseries"] = _tree_hash(V3_TIMESERIES)
    hashes["kline_daily_enriched"] = _tree_hash(KLINE)
    return hashes


def _known_limits() -> list[str]:
    return [
        "R591 is a diagnostic portfolio simulation, not project_formal evidence, and does not establish tradability, capacity, or production readiness.",
        "R591 extends only the recent window; the R526 PIT membership ends at 2026-11-05.",
        "Membership after 2026-11-05 uses data/hs300/current_members.json as_of 2026-12-04; extension_is_pit=false and this is lookahead-contaminated.",
        "If the official 000300.SH index series does not cover 2026-12-02, R591 is data_gap for the official HS300 gate; equal-weight HS300 is reported only as a diagnostic proxy and cannot substitute for the official benchmark.",
        "The extended window is diagnostic and is not independent out-of-sample evidence; R578 used the same historical factor and macro sources.",
        "R588 reports 0/73 IC-level pair confirmations on the extended window. R591 asks a separate portfolio-level question and does not contradict R588.",
        "R578/R588/R589/R590, the R577A 73-pair set, and the R526 PIT membership files are not modified.",
        "The v3 extension dataset is internal research input; active_version remains null.",
        "R591 uses R578's frozen conditional_equal construction, score_field=score, equal sizing, open_t+1, no leverage, and max exposure 100%.",
        "The reported extended_recent_excess_sharpe is a recent-window proxy: annualized extended-recent excess divided by the extended-recent strategy annual-return/sharpe volatility proxy. R578's published 0.853 excess_sharpe is full-period and is reported separately for reference.",
        "No active version, orders, paper target, leverage, or production enablement is produced.",
    ]


def scientific_design() -> dict[str, Any]:
    return {
        "question": (
            "Does R578's conditional_equal portfolio retain positive excess return "
            "versus HS300 when the recent window is extended from 2026-11-05 to "
            "2026-12-02, even though R588 reports 0/73 IC-pair confirmations?"
        ),
        "hypothesis": (
            "Portfolio-level excess return may remain positive even when the "
            "underlying IC-pair gate fails; this diagnostic separates IC-level "
            "failure from portfolio-level performance and is not independent OOS."
        ),
        "source_research_id": "R578",
        "source_result": str(R578_RESULT.relative_to(ROOT)),
        "source_result_sha256": sha256(R578_RESULT),
        "source_preregistration_sha256": sha256(R578_PREREG),
        "primary_variant": "conditional_equal",
        "score_field": "score",
        "sizing": "equal",
        "costs": list(COSTS),
        "r578_confirmed_pair_count": 73,
        "r578_macro_count": 18,
        "r578_factor_count": 13,
        "windows": {
            "train_start": str(TRAIN_START),
            "train_end": str(TRAIN_END),
            "validation_start": str(VALIDATION_START),
            "validation_end": str(VALIDATION_END),
            "recent_start": str(RECENT_START),
            "original_end": str(ORIGINAL_END),
            "extended_end": str(EXTENDED_END),
            "incremental_window": [str(ORIGINAL_END + date.resolution), str(EXTENDED_END)],
            "expected_incremental_sessions": EXPECTED_EXTENSION_SESSIONS,
        },
        "membership_extension": {
            "source": str(CURRENT_MEMBERS.relative_to(ROOT)),
            "source_as_of": "2026-12-04",
            "base_membership": str(MEMBERSHIP.relative_to(ROOT)),
            "base_membership_end": str(ORIGINAL_END),
            "extension_start": "2026-11-06",
            "extension_end": str(EXTENDED_END),
            "extension_is_pit": False,
            "policy": "R588-equivalent current-member extension for recent-only dates; fail-closed if the source is unavailable or not as-of 2026-12-04",
        },
        "benchmark_requirement": {
            "id": "000300.SH",
            "required_end": str(EXTENDED_END),
            "data_gap_policy": "If the official HS300 index does not cover the extended end, publish data_gap; do not substitute equal-weight HS300 for the official gate.",
        },
        "metric_definitions": {
            "extended_recent_excess_hs300_annual": "annualize(total strategy excess over HS300 in the extended recent window, using 252 / returns_observations)",
            "extended_recent_excess_sharpe": "extended_recent_excess_hs300_annual / extended_recent_strategy_vol_proxy; vol_proxy = strategy annual_return / strategy sharpe",
            "incremental_daily_excess_mean": "mean of daily strategy-minus-HS300 returns for 2026-11-06..2026-12-02",
            "incremental_annualized_mean_excess": "incremental_daily_excess_mean * 252",
            "incremental_daily_excess_sharpe": "incremental_daily_excess_mean / sample_stdev * sqrt(252)",
        },
        "gates": {
            "extended_recent_excess_hs300_annual_positive": True,
            "extended_recent_excess_sharpe_positive": True,
            "r578_excess_sharpe_min": R578_EXCESS_SHARPE_MIN,
            "r578_excess_sharpe_min_is_reference_only": True,
            "benchmark_covers_extended_end_required": True,
            "known_limits": _known_limits(),
        },
        "standard_validation": {
            "schema_version": 1,
            "suite_version": "v1",
            "gbm": {
                "required": False,
                "status": "not_applicable",
                "reason": "diagnostic portfolio simulation; no GBM claim",
            },
            "parameter_mc": {
                "required": False,
                "status": "not_applicable",
                "reason": "R578 variant, windows, costs, and construction are frozen; no parameter search",
            },
        },
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
    }


def freeze_preregistration(root: Path = ROOT) -> Path:
    if PREREG.exists() or PREREG.with_name(PREREG.name + ".sha256").exists():
        raise FileExistsError(PREREG)
    design = scientific_design()
    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": design["question"],
        "hypothesis": design["hypothesis"],
        "study_scope": "research_only",
        "runner": RUNNER,
        "runner_sha256": sha256(Path(__file__).resolve()),
        "data_source": f"project_data_{V3_ID}_with_r526_pit_plus_r588_current_members_extension",
        "input_hashes": _input_hashes(),
        "parameters": design,
        "sample": design["windows"],
        "execution": {
            "matching": "open_t+1",
            "cost_multiplier": 2,
            "cost_stress_multiplier": 3,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "gates": design["gates"],
        "falsification_checks": [
            "R578 source result hash is bound and primary variant is conditional_equal",
            "only the extended recent window changes; train and validation are unchanged",
            "membership extension is the R588 current_members convention and is not PIT",
            "R588 IC-level failure is reported separately from the portfolio-level result",
            "2x and 3x costs are reported; no 5x or production output",
            "R578/R588/R589/R590 and R577A/R526 files are not modified",
            "active_version is null and no orders or paper target are generated",
        ],
        "output_policy": design["output_policy"],
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    ResearchPreregistration.model_validate(payload)
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    _write_immutable(PREREG, raw)
    return PREREG


def _verify_binding(root: Path = ROOT) -> str:
    verify_sidecar(PREREG)
    prereg = json.loads(PREREG.read_text(encoding="utf-8"))
    if prereg["runner_sha256"] != sha256(Path(__file__).resolve()):
        raise RuntimeError("R591 runner hash changed")
    for name, expected in _input_hashes().items():
        if prereg["input_hashes"].get(name) != expected:
            raise RuntimeError(f"R591 input changed: {name}")
    if prereg["parameters"]["primary_variant"] != "conditional_equal":
        raise RuntimeError("R591 primary variant changed")
    if tuple(prereg["parameters"]["costs"]) != COSTS:
        raise RuntimeError("R591 cost set changed")
    return verify_sidecar(PREREG)


class _PatchedR578Data:
    """Temporarily route R578 panel construction through extended data."""

    def __init__(self, membership: pl.DataFrame) -> None:
        self.membership = membership
        self._old: tuple[Any, Any] | None = None

    def __enter__(self) -> None:
        self._old = (R578._load_membership, R578._load_price_panel)
        R578._load_membership = lambda root: self.membership
        R578._load_price_panel = _load_extended_price_panel

    def __exit__(self, *exc: Any) -> None:
        assert self._old is not None
        R578._load_membership, R578._load_price_panel = self._old


def _load_extended_price_panel(root: Path, membership: pl.DataFrame) -> pl.DataFrame:
    """R547 price loader with the R591 extended END, without mutating R547."""
    root = Path(root)
    symbols = sorted(membership["symbol"].unique().to_list())
    paths = sorted((root / "data" / "kline_daily_enriched").glob("date=*/part.parquet"))
    if not paths:
        raise FileNotFoundError(root / "data" / "kline_daily_enriched")
    prices = (
        pl.scan_parquet([str(path) for path in paths])
        .filter(
            pl.col("symbol").is_in(symbols)
            & (pl.col("date") >= R547.LOAD_START)
            & (pl.col("date") <= EXTENDED_END)
        )
        .select(
            [
                "symbol",
                "date",
                "close",
                "raw_close",
                "open",
                "high",
                "low",
                "volume",
                "amount",
                "turnover_rate",
                "consecutive_limit_ups",
            ]
        )
        .collect()
        .sort(["symbol", "date"])
    ).with_columns(
        pl.coalesce([pl.col("raw_close"), pl.col("close")]).alias("raw_close"),
        (
            pl.col("close").shift(-R547.HORIZON).over("symbol") / pl.col("close") - 1.0
        ).alias("forward_return_5d"),
        pl.when((pl.col("turnover_rate") > 0) & (pl.col("volume") > 0))
        .then((pl.col("close") * pl.col("volume") / pl.col("turnover_rate")).log())
        .otherwise(None)
        .alias("log_float_mv"),
    )
    industry = R530.load_pit_industry(root)
    prices = R530.map_industry_asof(prices, industry)
    panel = prices.join(membership, on=["symbol", "date"], how="inner").sort(
        ["date", "symbol"]
    )
    if panel.height == 0:
        raise RuntimeError("R591 extended price panel is empty")
    if panel["date"].max() != EXTENDED_END:
        raise RuntimeError(f"R591 extended price panel ends at {panel['date'].max()}")
    duplicates = panel.group_by(["symbol", "date"]).len().filter(pl.col("len") > 1)
    if duplicates.height:
        raise RuntimeError("R591 extended price panel has duplicate symbol/date rows")
    return panel


def _load_extended_membership() -> tuple[pl.DataFrame, dict[str, Any]]:
    membership, evidence = R588._load_extended_membership()
    if int(evidence["extension_sessions"]) != EXPECTED_EXTENSION_SESSIONS:
        raise RuntimeError(
            f"R591 expected {EXPECTED_EXTENSION_SESSIONS} extension sessions, "
            f"got {evidence['extension_sessions']}"
        )
    if evidence.get("extension_is_pit") is not False:
        raise RuntimeError("R591 membership extension must be explicitly non-PIT")
    return membership, evidence


def _build_extended_panel(
    root: Path = ROOT,
) -> tuple[pl.DataFrame, pl.DataFrame, dict[str, Any], dict[str, Any]]:
    membership, membership_evidence = _load_extended_membership()
    with _PatchedR578Data(membership):
        panel, candidate_panel, coverage = R578.build_score_panel(root)
    if panel["date"].max() != EXTENDED_END:
        raise RuntimeError(f"R591 score panel does not end at {EXTENDED_END}")
    if coverage.get("date_max") != str(EXTENDED_END):
        raise RuntimeError(f"R591 score coverage date_max={coverage.get('date_max')}")
    return panel, candidate_panel, coverage, membership_evidence


def _load_hs300_returns(service: Any) -> tuple[dict[str, float], dict[str, Any]]:
    frame = service.engine.repo.get_index_daily(
        "000300.SH",
        RECENT_START,
        EXTENDED_END,
        columns=["date", "close"],
    )
    frame = frame.filter(
        pl.col("close").is_not_null() & (pl.col("close") > 0)
    ).sort("date")
    if frame.height < 2:
        return {}, {
            "id": "000300.SH",
            "start": None,
            "end": None,
            "required_end": str(EXTENDED_END),
            "covers_extended_end": False,
            "missing_sessions": [
                str(value)
                for value in sorted(
                    date.fromisoformat(path.parent.name.removeprefix("date="))
                    for path in KLINE.glob("date=*/part.parquet")
                    if date.fromisoformat(path.parent.name.removeprefix("date="))
                    > ORIGINAL_END
                    and date.fromisoformat(path.parent.name.removeprefix("date="))
                    <= EXTENDED_END
                )
            ],
            "reason": "official HS300 index series is empty",
        }
    dates = [str(value)[:10] for value in frame["date"].to_list()]
    closes = [float(value) for value in frame["close"].to_list()]
    end = date.fromisoformat(dates[-1])
    all_extension_dates = sorted(
        date.fromisoformat(path.parent.name.removeprefix("date="))
        for path in KLINE.glob("date=*/part.parquet")
        if date.fromisoformat(path.parent.name.removeprefix("date=")) > end
        and date.fromisoformat(path.parent.name.removeprefix("date=")) <= EXTENDED_END
    )
    coverage = {
        "id": "000300.SH",
        "start": dates[0],
        "end": dates[-1],
        "required_end": str(EXTENDED_END),
        "covers_extended_end": end >= EXTENDED_END,
        "missing_sessions": [str(value) for value in all_extension_dates],
        "reason": None if end >= EXTENDED_END else "official HS300 index ends before extended end",
    }
    returns = {
        dates[index]: closes[index] / closes[index - 1] - 1.0
        for index in range(1, len(dates))
    }
    return returns, coverage

def _load_r578_source() -> dict[str, Any]:
    verify_sidecar(R578_RESULT)
    payload = json.loads(R578_RESULT.read_text(encoding="utf-8"))
    if payload.get("research_id") != "R578":
        raise RuntimeError("R591 source is not R578")
    design = (payload.get("metrics") or {}).get("design") or {}
    if design.get("primary_variant") != "conditional_equal":
        raise RuntimeError("R578 primary variant changed")
    if payload.get("conclusion") != "admitted_for_research":
        raise RuntimeError("R578 source is not admitted_for_research")
    return payload


def _r578_reference(payload: dict[str, Any]) -> dict[str, Any]:
    relative = payload["metrics"]["relative_metrics"]
    variants = payload["metrics"]["variants"]["conditional_equal"]["recent"]
    reference: dict[str, Any] = {
        "published_full_period_excess_sharpe": float(relative["excess_sharpe"]),
        "published_recent_annual_excess": float(relative["excess_hs300_recent"]),
        "published_recent_total_excess": float(relative["recent_comparison"]["excess_hs300"]),
        "costs": {},
    }
    for cost in COSTS:
        row = variants[cost]
        comparison = row["comparison"]
        stats = row["stats"]
        annual = R578._annualize(
            float(comparison["excess_hs300"]),
            int(comparison["returns_observations"]),
        )
        strategy_sharpe = float(stats.get("sharpe") or 0.0)
        strategy_annual = float(stats.get("annual_return") or 0.0)
        vol_proxy = strategy_annual / strategy_sharpe if strategy_sharpe > 0 else None
        reference["costs"][cost] = {
            "start": row["start"],
            "end": row["end"],
            "returns_observations": int(comparison["returns_observations"]),
            "strategy_return": float(comparison["strategy_return"]),
            "hs300_return": float(comparison["hs300_return"]),
            "excess_hs300_total": float(comparison["excess_hs300"]),
            "excess_hs300_annual": round(float(annual), 8),
            "excess_sharpe_recent_proxy": (
                round(float(annual / vol_proxy), 8)
                if vol_proxy is not None and vol_proxy > 0
                else None
            ),
            "strategy_vol_proxy": round(float(vol_proxy), 8)
            if vol_proxy is not None
            else None,
            "max_drawdown": stats.get("max_drawdown"),
            "stats": stats,
        }
    return reference


def _daily_stats(values: list[float]) -> dict[str, Any]:
    if not values:
        return {
            "observations": 0,
            "mean": None,
            "annualized_mean": None,
            "sharpe": None,
            "cumulative": None,
            "positive_ratio": None,
        }
    mean_daily = statistics.fmean(values)
    stdev = statistics.stdev(values) if len(values) > 1 else None
    return {
        "observations": len(values),
        "mean": round(mean_daily, 10),
        "annualized_mean": round(mean_daily * 252.0, 10),
        "sharpe": (
            round(mean_daily / stdev * math.sqrt(252.0), 8)
            if stdev is not None and stdev > 0.0
            else None
        ),
        "cumulative": round(math.prod(1.0 + value for value in values) - 1.0, 10),
        "positive_ratio": round(sum(value > 0.0 for value in values) / len(values), 6),
    }


def _incremental_stats(
    curve: list[dict[str, Any]],
    hs300: dict[str, float],
    equal_weight: dict[str, float],
) -> dict[str, Any]:
    strategy = R554._curve_returns(curve)

    def build(benchmark: dict[str, float], *, require_complete: bool) -> dict[str, Any]:
        excess_by_date = {
            day: float(strategy[day] - benchmark[day])
            for day in sorted(set(strategy).intersection(benchmark))
            if ORIGINAL_END < date.fromisoformat(day) <= EXTENDED_END
        }
        dates = sorted(excess_by_date)
        values = [excess_by_date[day] for day in dates]
        if require_complete and len(values) != EXPECTED_EXTENSION_SESSIONS:
            raise RuntimeError(
                f"R591 incremental excess observations={len(values)}, "
                f"expected={EXPECTED_EXTENSION_SESSIONS}"
            )
        stats = _daily_stats(values)
        end = date.fromisoformat(dates[-1]) if dates else None
        return {
            "start": dates[0] if dates else None,
            "end": dates[-1] if dates else None,
            "observations": len(values),
            "complete": len(values) == EXPECTED_EXTENSION_SESSIONS,
            "daily_excess_hs300_mean": stats["mean"],
            "daily_excess_hs300_annualized_mean": stats["annualized_mean"],
            "daily_excess_hs300_sharpe": stats["sharpe"],
            "daily_excess_hs300_cumulative": stats["cumulative"],
            "daily_excess_hs300_positive_ratio": stats["positive_ratio"],
            "strategy_return": (
                R554._period_return(strategy, ORIGINAL_END, end)
                if end is not None
                else None
            ),
            "benchmark_return": (
                R554._period_return(benchmark, ORIGINAL_END, end)
                if end is not None
                else None
            ),
            "excess_hs300": (
                round(
                    R554._period_return(strategy, ORIGINAL_END, end)
                    - R554._period_return(benchmark, ORIGINAL_END, end),
                    8,
                )
                if end is not None
                else None
            ),
        }

    return {
        "official_hs300": build(hs300, require_complete=False),
        "equal_weight_hs300": build(equal_weight, require_complete=True),
    }


def _extended_metrics(
    run: dict[str, Any],
    hs300: dict[str, float],
    equal_weight: dict[str, float],
    benchmark_coverage: dict[str, Any],
) -> dict[str, Any]:
    strategy = R554._curve_returns(run["curve"])
    stats = run["stats"]
    strategy_return = R554._period_return(strategy, RECENT_START, EXTENDED_END)
    equal_weight_return = R554._period_return(
        equal_weight, RECENT_START, EXTENDED_END
    )
    observations = len(
        [
            day
            for day in strategy
            if RECENT_START < date.fromisoformat(day) <= EXTENDED_END
        ]
    )
    strategy_sharpe = float(stats.get("sharpe") or 0.0)
    strategy_annual = float(stats.get("annual_return") or 0.0)
    vol_proxy = strategy_annual / strategy_sharpe if strategy_sharpe > 0 else None

    official_complete = bool(benchmark_coverage.get("covers_extended_end"))
    official_excess = None
    official_annual = None
    official_sharpe = None
    official_hs300_return = None
    official_partial: dict[str, Any] | None = None
    if official_complete:
        official_hs300_return = R554._period_return(
            hs300, RECENT_START, EXTENDED_END
        )
        official_excess = strategy_return - official_hs300_return
        official_annual = R578._annualize(official_excess, observations)
        official_sharpe = (
            official_annual / vol_proxy
            if vol_proxy is not None and vol_proxy > 0
            else None
        )
    elif benchmark_coverage.get("end") is not None:
        partial_end = date.fromisoformat(str(benchmark_coverage["end"]))
        partial_strategy = R554._period_return(strategy, RECENT_START, partial_end)
        partial_hs300 = R554._period_return(hs300, RECENT_START, partial_end)
        partial_observations = len(
            [
                day
                for day in strategy
                if RECENT_START < date.fromisoformat(day) <= partial_end
            ]
        )
        partial_excess = partial_strategy - partial_hs300
        official_partial = {
            "start": str(RECENT_START),
            "end": str(partial_end),
            "observations": partial_observations,
            "strategy_return": round(partial_strategy, 8),
            "hs300_return": round(partial_hs300, 8),
            "excess_hs300": round(partial_excess, 8),
            "excess_hs300_annual": round(
                R578._annualize(partial_excess, partial_observations), 8
            ),
        }

    equal_weight_excess = strategy_return - equal_weight_return
    equal_weight_annual = R578._annualize(equal_weight_excess, observations)
    equal_weight_sharpe = (
        equal_weight_annual / vol_proxy
        if vol_proxy is not None and vol_proxy > 0
        else None
    )
    return {
        "start": run["start"],
        "end": run["end"],
        "cost": run["cost"],
        "returns_observations": observations,
        "strategy_return": round(strategy_return, 8),
        "hs300_return": round(official_hs300_return, 8)
        if official_hs300_return is not None
        else None,
        "excess_hs300_total": round(official_excess, 8)
        if official_excess is not None
        else None,
        "excess_hs300_annual": round(float(official_annual), 8)
        if official_annual is not None
        else None,
        "excess_sharpe": round(float(official_sharpe), 8)
        if official_sharpe is not None
        else None,
        "official_hs300_covers_extended_end": official_complete,
        "official_hs300_partial": official_partial,
        "equal_weight_hs300_return": round(equal_weight_return, 8),
        "equal_weight_excess_total": round(equal_weight_excess, 8),
        "equal_weight_excess_annual": round(float(equal_weight_annual), 8),
        "equal_weight_excess_sharpe": round(float(equal_weight_sharpe), 8)
        if equal_weight_sharpe is not None
        else None,
        "strategy_vol_proxy": round(float(vol_proxy), 8)
        if vol_proxy is not None
        else None,
        "max_drawdown": stats.get("max_drawdown"),
        "avg_exposure": stats.get("avg_exposure"),
        "trade_count": run["trade_count"],
        "stats": stats,
        "formal_evidence": run["formal_evidence"],
        "incremental": _incremental_stats(run["curve"], hs300, equal_weight),
    }

def _gate(
    extended: dict[str, Any],
    reference: dict[str, Any],
    benchmark_coverage: dict[str, Any],
) -> dict[str, Any]:
    data_gap = not bool(benchmark_coverage.get("covers_extended_end"))
    per_cost: dict[str, Any] = {}
    for cost in COSTS:
        row = extended[cost]
        checks = {
            "extended_recent_excess_hs300_annual_positive": (
                row["excess_hs300_annual"] is not None
                and row["excess_hs300_annual"] > 0.0
            ),
            "extended_recent_excess_sharpe_positive": (
                row["excess_sharpe"] is not None and row["excess_sharpe"] > 0.0
            ),
            "r578_excess_sharpe_min_reference": (
                row["excess_sharpe"] is not None
                and row["excess_sharpe"] >= R578_EXCESS_SHARPE_MIN
            ),
        }
        primary_checks = {
            "extended_recent_excess_hs300_annual_positive": checks[
                "extended_recent_excess_hs300_annual_positive"
            ],
            "extended_recent_excess_sharpe_positive": checks[
                "extended_recent_excess_sharpe_positive"
            ],
        }
        per_cost[cost] = {
            "checks": checks,
            "primary_checks": primary_checks,
            "pass": all(primary_checks.values()),
            "r578_excess_sharpe_min_pass": checks[
                "r578_excess_sharpe_min_reference"
            ],
            "extended_recent_excess_hs300_annual": row["excess_hs300_annual"],
            "extended_recent_excess_sharpe": row["excess_sharpe"],
            "equal_weight_hs300_excess_annual": row["equal_weight_excess_annual"],
            "equal_weight_hs300_excess_sharpe": row["equal_weight_excess_sharpe"],
            "r578_original_recent_excess_hs300_annual": reference["costs"][cost][
                "excess_hs300_annual"
            ],
            "r578_original_recent_excess_sharpe": reference["costs"][cost][
                "excess_sharpe_recent_proxy"
            ],
        }
    primary_pass = per_cost[PRIMARY_COST]["pass"]
    stress_pass = per_cost[STRESS_COST]["pass"]
    overall_pass = (not data_gap) and primary_pass and stress_pass
    failed = []
    if data_gap:
        failed.append("official_hs300_missing_extended_end")
    failed.extend(
        f"{cost}:{name}"
        for cost, row in per_cost.items()
        for name, passed in row["primary_checks"].items()
        if not passed
    )
    return {
        "pass": overall_pass,
        "data_gap": data_gap,
        "status": "data_gap" if data_gap else ("pass" if overall_pass else "reject"),
        "primary_cost": PRIMARY_COST,
        "stress_cost": STRESS_COST,
        "primary_pass": primary_pass,
        "stress_pass": stress_pass,
        "per_cost": per_cost,
        "checks": {
            "official_hs300_covers_extended_end": not data_gap,
            "2x_extended_recent_positive": per_cost["2x"]["pass"],
            "3x_extended_recent_positive": per_cost["3x"]["pass"],
        },
        "failed": failed,
        "benchmark_coverage": benchmark_coverage,
        "r578_excess_sharpe_min": R578_EXCESS_SHARPE_MIN,
        "r578_excess_sharpe_min_reference_only": True,
        "r578_published_full_period_excess_sharpe": R578_PUBLISHED_EXCESS_SHARPE,
        "r578_published_recent_annual_excess": R578_PUBLISHED_RECENT_ANNUAL_EXCESS,
        "r578_published_recent_total_excess": R578_PUBLISHED_RECENT_TOTAL_EXCESS,
        "contract_note": (
            "diagnostic_simulation cannot use admitted_for_research; "
            "a passing portfolio gate maps to diagnostic_only; missing official "
            "HS300 coverage maps to data_gap."
        ),
    }

def _standard_validation_receipt() -> dict[str, Any]:
    receipt = build_standard_validation_receipt(
        {
            "status": "not_applicable",
            "reason": "Diagnostic portfolio simulation; no GBM standard-validation claim.",
        },
        {
            "status": "not_applicable",
            "reason": "R578 construction, windows, costs, and gates are frozen; no parameter search.",
        },
        artifacts=[],
    )
    checked = check_standard_validation_constraints(
        receipt, research_type=RESEARCH_TYPE
    )
    if not checked["pass"]:
        raise RuntimeError(f"R591 standard validation failed: {checked['errors']}")
    return receipt


def run_study(root: Path = ROOT) -> dict[str, Any]:
    _verify_binding(root)
    r578_source = _load_r578_source()
    reference = _r578_reference(r578_source)
    panel, candidate_panel, coverage, membership_evidence = _build_extended_panel(root)
    runtime = R542.load_runtime(root)
    p5 = runtime["p5"]
    service = p5.portfolio._service()
    hs300, benchmark_coverage = _load_hs300_returns(service)
    equal_weight = R554._load_equal_weight_returns(candidate_panel)
    prepared = R578._prepare(
        runtime, service, panel, RECENT_START, EXTENDED_END
    )
    extended_runs: dict[str, dict[str, Any]] = {}
    for cost in COSTS:
        run = R578._run_window(
            runtime,
            service,
            prepared,
            score_field="score",
            sizing="equal",
            start=RECENT_START,
            end=EXTENDED_END,
            cost_label=cost,
            label=f"r591_extended_recent_{cost}",
        )
        extended_runs[cost] = _extended_metrics(
            run, hs300, equal_weight, benchmark_coverage
        )
    gate = _gate(extended_runs, reference, benchmark_coverage)
    contract_conclusion = (
        "data_gap"
        if gate["data_gap"]
        else "diagnostic_only"
        if gate["pass"]
        else "rejected"
    )
    requested_conclusion = (
        "data_gap"
        if gate["data_gap"]
        else "admitted_for_research"
        if gate["pass"]
        else "rejected"
    )
    negative = []
    if gate["data_gap"]:
        negative.append(
            "Official 000300.SH HS300 index does not cover the extended recent end; "
            f"index_end={benchmark_coverage.get('end')}, required_end={EXTENDED_END}, "
            f"missing_sessions={benchmark_coverage.get('missing_sessions')}."
        )
    if not gate["pass"] and not gate["data_gap"]:
        negative = [
            f"{cost}: extended recent excess_annual={extended_runs[cost]['excess_hs300_annual']}, "
            f"excess_sharpe={extended_runs[cost]['excess_sharpe']}"
            for cost in COSTS
        ]
    negative.extend(
        [
            "R588 reports 0/73 IC-level pair confirmations on the extended window; R591 tests portfolio-level excess separately.",
            "R591 uses a non-PIT current_members.json extension for 2026-11-06..2026-12-02.",
        ]
    )
    receipt = _standard_validation_receipt()
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "conclusion": contract_conclusion,
        "requested_conclusion": requested_conclusion,
        "gate_results": {
            **gate,
            "contract_conclusion": contract_conclusion,
            "requested_conclusion": requested_conclusion,
        },
        "metrics": {
            "design": scientific_design(),
            "source_r578": {
                "result_sha256": sha256(R578_RESULT),
                "preregistration_sha256": sha256(R578_PREREG),
                "runner_sha256": sha256(R578_RUNNER),
                "relative_metrics": {
                    "excess_hs300_annual": float(
                        r578_source["metrics"]["relative_metrics"]["excess_hs300_annual"]
                    ),
                    "excess_hs300_recent": float(
                        r578_source["metrics"]["relative_metrics"]["excess_hs300_recent"]
                    ),
                    "excess_sharpe": float(
                        r578_source["metrics"]["relative_metrics"]["excess_sharpe"]
                    ),
                },
                "reference": reference,
            },
            "membership_extension": membership_evidence,
            "benchmark_coverage": benchmark_coverage,
            "coverage": coverage,
            "extended_recent": extended_runs,
            "comparison_to_r578": {
                cost: {
                    "extended_recent_excess_hs300_annual": extended_runs[cost][
                        "excess_hs300_annual"
                    ],
                    "r578_original_recent_excess_hs300_annual": reference["costs"][cost][
                        "excess_hs300_annual"
                    ],
                    "delta_excess_hs300_annual": (
                        round(
                            extended_runs[cost]["excess_hs300_annual"]
                            - reference["costs"][cost]["excess_hs300_annual"],
                            8,
                        )
                        if extended_runs[cost]["excess_hs300_annual"] is not None
                        else None
                    ),
                    "extended_recent_excess_hs300_total": extended_runs[cost][
                        "excess_hs300_total"
                    ],
                    "r578_original_recent_excess_hs300_total": reference["costs"][cost][
                        "excess_hs300_total"
                    ],
                    "delta_excess_hs300_total": (
                        round(
                            extended_runs[cost]["excess_hs300_total"]
                            - reference["costs"][cost]["excess_hs300_total"],
                            8,
                        )
                        if extended_runs[cost]["excess_hs300_total"] is not None
                        else None
                    ),
                    "extended_recent_excess_sharpe": extended_runs[cost][
                        "excess_sharpe"
                    ],
                    "r578_original_recent_excess_sharpe_proxy": reference["costs"][
                        cost
                    ]["excess_sharpe_recent_proxy"],
                    "delta_excess_sharpe": (
                        round(
                            extended_runs[cost]["excess_sharpe"]
                            - reference["costs"][cost]["excess_sharpe_recent_proxy"],
                            8,
                        )
                        if extended_runs[cost]["excess_sharpe"] is not None
                        and reference["costs"][cost]["excess_sharpe_recent_proxy"]
                        is not None
                        else None
                    ),
                    "extended_recent_strategy_return": extended_runs[cost][
                        "strategy_return"
                    ],
                    "r578_original_recent_strategy_return": reference["costs"][cost][
                        "strategy_return"
                    ],
                    "delta_strategy_return": round(
                        extended_runs[cost]["strategy_return"]
                        - reference["costs"][cost]["strategy_return"],
                        8,
                    ),
                    "extended_recent_max_drawdown": extended_runs[cost]["max_drawdown"],
                    "r578_original_recent_max_drawdown": reference["costs"][cost][
                        "max_drawdown"
                    ],
                    "delta_max_drawdown": (
                        round(
                            extended_runs[cost]["max_drawdown"]
                            - reference["costs"][cost]["max_drawdown"],
                            8,
                        )
                        if extended_runs[cost]["max_drawdown"] is not None
                        and reference["costs"][cost]["max_drawdown"] is not None
                        else None
                    ),
                }
                for cost in COSTS
            },
            "incremental_window": {
                cost: extended_runs[cost]["incremental"] for cost in COSTS
            },
            "gate": gate,
            "standard_validation": receipt,
            "known_limits": _known_limits(),
            "output_policy": scientific_design()["output_policy"],
        },
        "source_result_hashes": [
            sha256(R578_RESULT),
            sha256(R588_RESULT),
            sha256(R576_RESULT),
            sha256(R577_RESULT),
            sha256(R577A_RESULT),
            _tree_hash(V3_TIMESERIES),
            _tree_hash(KLINE),
            sha256(CURRENT_MEMBERS),
        ],
        "formal_evidence": None,
        "known_limits": _known_limits(),
        "negative_knowledge": negative,
        "output_policy": scientific_design()["output_policy"],
    }


def render_markdown(payload: dict[str, Any]) -> str:
    metrics = payload["metrics"]
    extended = metrics["extended_recent"]
    reference = metrics["source_r578"]["reference"]
    gate = metrics["gate"]
    coverage = metrics["benchmark_coverage"]

    def fmt(value: Any, pattern: str = "+.6f") -> str:
        return "NA" if value is None else format(value, pattern)

    lines = [
        "# R591 R578 conditional_equal 扩展 recent window 复测",
        "",
        "> research_type=`diagnostic_simulation`；仅组合诊断，不是 project_formal，不产生 active version、订单或纸面目标。",
        "> R588 报告 IC 层面 0/73 失效；R591 单独检查组合层面的 extended recent 超额。",
        "",
        "## 结论",
        "",
        f"- 合同结论：`{payload['conclusion']}`",
        f"- 请求的结论映射：`{payload['requested_conclusion']}`（`diagnostic_simulation` 合同不允许 `admitted_for_research`）",
        f"- gate status：`{gate['status']}`；data_gap=`{gate['data_gap']}`；primary gate=`{gate['pass']}`",
        "- R588 IC-level 0/73 与 R591 portfolio-level 结果分开报告。",
        "",
        "## Benchmark 覆盖",
        "",
        f"- official HS300：`{coverage['id']}`，start={coverage.get('start')}，end={coverage.get('end')}，required_end={coverage.get('required_end')}",
        f"- covers extended end：`{coverage.get('covers_extended_end')}`；missing sessions：{coverage.get('missing_sessions')}",
        f"- 原因：{coverage.get('reason') or 'none'}",
        "",
        "## Extended recent 结果",
        "",
        "| cost | strategy return | official HS300 return | official excess total | official excess annual | official excess_sharpe | equal-weight excess annual | equal-weight excess_sharpe | max drawdown | trades | observations |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for cost in COSTS:
        row = extended[cost]
        lines.append(
            f"| {cost} | {fmt(row['strategy_return'])} | {fmt(row['hs300_return'])} | "
            f"{fmt(row['excess_hs300_total'])} | {fmt(row['excess_hs300_annual'])} | "
            f"{fmt(row['excess_sharpe'])} | {fmt(row['equal_weight_excess_annual'])} | "
            f"{fmt(row['equal_weight_excess_sharpe'])} | {fmt(row['max_drawdown'])} | "
            f"{row['trade_count']} | {row['returns_observations']} |"
        )
    lines += [
        "",
        "## R578 原 recent 对比",
        "",
        "| cost | R578 original strategy return | R578 original excess total | R578 original excess annual | R578 original excess_sharpe proxy | extended excess annual delta | extended excess_sharpe delta |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for cost in COSTS:
        original = reference["costs"][cost]
        delta = metrics["comparison_to_r578"][cost]
        lines.append(
            f"| {cost} | {fmt(original['strategy_return'])} | "
            f"{fmt(original['excess_hs300_total'])} | {fmt(original['excess_hs300_annual'])} | "
            f"{fmt(original['excess_sharpe_recent_proxy'])} | "
            f"{fmt(delta['delta_excess_hs300_annual'])} | {fmt(delta['delta_excess_sharpe'])} |"
        )
    lines += [
        "",
        "R578 published full-period `excess_sharpe` reference: "
        f"{reference['published_full_period_excess_sharpe']:.6f}；"
        f"published recent annual excess: {reference['published_recent_annual_excess']:.6f}。",
        "",
        "## Official HS300 partial（仅到 index 可用日期）",
        "",
        "| cost | end | observations | strategy return | HS300 return | excess total | excess annual |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for cost in COSTS:
        row = extended[cost]["official_hs300_partial"]
        if row is None:
            lines.append(f"| {cost} | NA | 0 | NA | NA | NA | NA |")
        else:
            lines.append(
                f"| {cost} | {row['end']} | {row['observations']} | "
                f"{fmt(row['strategy_return'])} | {fmt(row['hs300_return'])} | "
                f"{fmt(row['excess_hs300'])} | {fmt(row['excess_hs300_annual'])} |"
            )
    lines += [
        "",
        "## 2026-11-06..2026-12-02 增量窗口",
        "",
        "### Equal-weight HS300 proxy（完整 19 sessions，诊断）",
        "",
        "| cost | observations | daily excess mean | annualized mean | daily excess sharpe | cumulative excess | strategy return | benchmark return |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for cost in COSTS:
        row = metrics["incremental_window"][cost]["equal_weight_hs300"]
        lines.append(
            f"| {cost} | {row['observations']} | {fmt(row['daily_excess_hs300_mean'], '+.8f')} | "
            f"{fmt(row['daily_excess_hs300_annualized_mean'])} | {fmt(row['daily_excess_hs300_sharpe'])} | "
            f"{fmt(row['daily_excess_hs300_cumulative'])} | {fmt(row['strategy_return'])} | "
            f"{fmt(row['benchmark_return'])} |"
        )
    lines += [
        "",
        "### Official HS300（仅覆盖到 index end）",
        "",
        "| cost | end | observations | daily excess mean | annualized mean | daily excess sharpe | cumulative excess |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for cost in COSTS:
        row = metrics["incremental_window"][cost]["official_hs300"]
        lines.append(
            f"| {cost} | {row['end']} | {row['observations']} | {fmt(row['daily_excess_hs300_mean'], '+.8f')} | "
            f"{fmt(row['daily_excess_hs300_annualized_mean'])} | {fmt(row['daily_excess_hs300_sharpe'])} | "
            f"{fmt(row['daily_excess_hs300_cumulative'])} |"
        )
    lines += [
        "",
        "## Gate",
        "",
        f"- status：`{gate['status']}`",
        f"- primary gate 2x：`{gate['per_cost']['2x']['pass']}`",
        f"- primary gate 3x：`{gate['per_cost']['3x']['pass']}`",
        f"- R578 `excess_sharpe_min={gate['r578_excess_sharpe_min']}` 仅作为 reference；本任务的显式 gate 是 excess annual > 0 且 excess_sharpe > 0。",
        f"- failed：{gate['failed']}",
        "",
        "## 数据与边界",
        "",
        f"- membership extension：{metrics['membership_extension']}",
        f"- panel coverage：{metrics['coverage']}",
        "",
        "## 已知限制",
        "",
        *[f"- {item}" for item in metrics["known_limits"]],
        "",
        "## 负知识",
        "",
        *[f"- {item}" for item in payload["negative_knowledge"]],
        "",
    ]
    return "\n".join(lines)

def publish_result(payload: dict[str, Any]) -> dict[str, Any]:
    prereg_hash = verify_sidecar(PREREG)
    envelope = ResearchResultEnvelope.model_validate(
        {
            "schema_version": 1,
            "research_id": RESEARCH_ID,
            "research_type": RESEARCH_TYPE,
            "runner": RUNNER,
            "runner_sha256": sha256(Path(__file__).resolve()),
            "preregistration_sha256": prereg_hash,
            "generated_at": payload["generated_at"],
            "conclusion": payload["conclusion"],
            "gate_results": payload["gate_results"],
            "metrics": payload["metrics"],
            "source_result_hashes": payload["source_result_hashes"],
            "formal_evidence": None,
            "known_limits": payload["known_limits"],
            "negative_knowledge": payload["negative_knowledge"],
            "output_policy": payload["output_policy"],
        }
    )
    return publish_research_artifacts(
        DATA,
        preregistration_path=PREREG,
        result=envelope,
        markdown=render_markdown(payload),
        operation="r591_r578_extended_recent_portfolio_retest_published",
    ).__dict__


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    args = parser.parse_args()
    if args.freeze_preregistration:
        path = freeze_preregistration(ROOT)
        print(json.dumps({"preregistration": path.relative_to(ROOT).as_posix()}))
        return 0
    if args.preflight:
        print(
            json.dumps(
                {
                    "design": scientific_design(),
                    "input_hashes": _input_hashes(),
                },
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
        )
        return 0
    if RESULT.exists() or MARKDOWN.exists():
        raise FileExistsError("R591 result already exists; refusing overwrite")
    payload = run_study(ROOT)
    published = publish_result(payload)
    print(
        json.dumps(
            {
                "research_id": RESEARCH_ID,
                "conclusion": payload["conclusion"],
                "requested_conclusion": payload["requested_conclusion"],
                "gate": payload["gate_results"],
                "extended_recent": {
                    cost: {
                        key: payload["metrics"]["extended_recent"][cost][key]
                        for key in (
                            "excess_hs300_annual",
                            "excess_sharpe",
                            "max_drawdown",
                            "strategy_return",
                        )
                    }
                    for cost in COSTS
                },
                "incremental_window": payload["metrics"]["incremental_window"],
                "published_result": str(published.get("result_path")),
                "result_sha256": published.get("result_sha256"),
                "ledger_record_id": published.get("ledger_record_id"),
            },
            ensure_ascii=False,
            indent=2,
            default=str,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
