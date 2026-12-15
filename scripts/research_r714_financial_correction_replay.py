#!/usr/bin/env python3
"""R714 replays the static control and four candidates after the financial repair.

The runner reuses the frozen R630 market inputs, R659A/R657A scoring, the four
R710–R713 candidate definitions and the R675 execution adapter.  The old
financial module is loaded only to reconstruct old scores and verify exact
pre-repair replay hashes; it never becomes the current scoring path.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import subprocess
import sys
from datetime import datetime
from functools import cache
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import numpy as np
import polars as pl

ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT / "scripts", ROOT / "backend"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import research_r630_fixed_current_universe_evaluation as r630  # noqa: E402
import research_r654_high_return_residual_composition as r654  # noqa: E402
import research_r657a_k6_cash_quality as r657  # noqa: E402
import research_r708_margin_flow as r708  # noqa: E402
import research_r710_opening_retest as r710  # noqa: E402
import research_r711_holder_retention as r711  # noqa: E402
import research_r712_analyst_retention as r712  # noqa: E402
import research_r713_accrual_retest as r713  # noqa: E402

RESEARCH_ID = "R714"
RESEARCH_TYPE = "diagnostic_simulation"
PREFIX = "r714_financial_correction_replay"
RUNNER = "scripts/research_r714_financial_correction_replay.py"
PLAN = "docs/research-audits/2026-12-15-stage05-financial-replay-plan.md"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r714_financial_correction_replay_preregistration.json"
)
PREREG = ROOT / RESEARCH_PREREGISTRATION
CONTROL = "static13_cq"
CANDIDATES = ("r710", "r711", "r712", "r713")
OLD_REV = "1f380aeed164ed505886cc7a8a76174d813da42e"
OLD_FINANCIALS = ROOT / "backend/app/backtest/fundamentals.py"
OLD_SHA256 = "1cced56d0a7373ae1828486bd4879723c3bf5426af5a43a3ccd64d41e9bc6817"
NEW_SHA256 = "538663ba5cf05ad7519ec9e0f5d55bf155d883c6011994b13982ccfb876614de"
CUTOFF = "2026-11-05"


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def canonical_sha256(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


@cache
def modules() -> dict[str, Any]:
    """Create the same private scoring/execution adapters used by R710–R713."""
    return {
        "r710": r708,
        "r711": r711._private_round(r711),
        "r712": r711._private_round(r712),
        "r713": r713._round(),
    }


@cache
def base() -> dict[str, Any]:
    return r708.previous._load_k7_inputs(lambda: r630._load_fixed_panel_and_prepared(ROOT))


RAW_SIGNAL_EVIDENCE: dict[str, Any] = {}


@cache
def fixed_raw_signals() -> dict[str, pl.DataFrame]:
    """Raw signals that do not call the financial module."""
    from app.data_quality.kline_partitions import non_trading_day_filter

    data = base()
    candidate_panel = data["candidate_panel"]
    start, end = r710.runtime.OUTER_WINDOWS["full"]
    scoped = candidate_panel.filter(
        non_trading_day_filter() & pl.col("date").is_between(start, end)
    )
    dates = scoped["date"].unique().sort().to_list()
    symbols = sorted(scoped["symbol"].unique().to_list())
    margin = r708.margin_panel(candidate_panel).rename({"r708_raw": r708.FACTOR_ID})
    holder, holder_evidence = r711.raw_factor(dates, symbols)
    analyst, analyst_evidence = r712.raw_factor(dates, symbols)
    margin_digest = hashlib.sha256()
    for path in r708.snapshot_paths():
        margin_digest.update(path.name.encode() + b"\0" + hashlib.sha256(path.read_bytes()).digest())
    RAW_SIGNAL_EVIDENCE.update(
        {
            "r47_analyst_manifest_sha256": analyst_evidence["manifest_sha256"],
            "r47_analyst_source_sha256": analyst_evidence["source_sha256"],
            "r47_analyst_calendar_sha256": analyst_evidence["calendar_sha256"],
            "r50_margin_snapshot_sha256": margin_digest.hexdigest(),
            "r87_holder_manifest_sha256": holder_evidence["manifest_sha256"],
            "r87_holder_source_sha256": holder_evidence["source_sha256"],
        }
    )
    return {
        "r710": margin,
        "r711": holder.rename({"raw": r711.FACTOR_ID}),
        "r712": analyst.rename({"raw": r712.FACTOR_ID}),
    }


def _old_module():
    blob = subprocess.check_output(
        ["git", "--no-lazy-fetch", "show", f"{OLD_REV}:{OLD_FINANCIALS.relative_to(ROOT)}"],
        cwd=ROOT,
    )
    if hashlib.sha256(blob).hexdigest() != OLD_SHA256:
        raise RuntimeError("R714 pinned pre-repair financial module changed")
    directory = TemporaryDirectory()
    path = Path(directory.name) / "fundamentals.py"
    path.write_bytes(blob)
    spec = importlib.util.spec_from_file_location("_r714_old_fundamentals", path)
    if spec is None or spec.loader is None:
        directory.cleanup()
        raise RuntimeError("R714 cannot load pinned financial module")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return directory, module


def _work_panel(*, old: bool) -> tuple[pl.DataFrame, dict[str, Any]]:
    data = base()
    symbols = list(data["universe"]["selected_symbols"])
    r632 = r654._r644()._r632b()
    cutoff = r654._constants()["end"]
    if not old:
        return r632.build_work_panel(symbols, cutoff=cutoff)
    directory, module = _old_module()
    original = r632.attach_fundamental_factors
    try:
        r632.attach_fundamental_factors = module.attach_fundamental_factors
        return r632.build_work_panel(symbols, cutoff=cutoff)
    finally:
        r632.attach_fundamental_factors = original
        directory.cleanup()


def _score_panel(work: pl.DataFrame) -> tuple[pl.DataFrame, dict[str, Any]]:
    """Reuse every historical candidate scoring entry on one corrected base panel."""
    data = base()
    r632 = r654._r644()._r632b()
    original = r632.build_work_panel
    try:
        r632.build_work_panel = lambda *args, **kwargs: (work, {})
        panel, _ = r654._build_injection_panel(
            data["panel"], data["candidate_panel"], data["universe"]
        )
    finally:
        r632.build_work_panel = original
    panel = panel.with_columns(
        pl.col("_r654_rank_ep_raw").cast(pl.Float64).alias("_r657_rank_ep_raw"),
        pl.col("_r654_rank_cash_quality_raw")
        .cast(pl.Float64)
        .alias("_r657_rank_cash_quality_raw"),
    )
    panel, cash_diagnostics = r657.materialize_cash_quality_scores(panel)
    from app.data_quality.kline_partitions import non_trading_day_filter

    start, end = r710.runtime.OUTER_WINDOWS["full"]
    work_scoped = work.filter(
        non_trading_day_filter() & pl.col("date").is_between(start, end)
    ).select("date", "symbol", pl.col("accrual").alias("accrual"))
    raws = {**fixed_raw_signals(), "r713": work_scoped}
    scored: pl.DataFrame | None = None
    candidate_fields: list[str] = []
    for key, module in modules().items():
        frame = module.score_panel(
            panel.join(raws[key], on=["date", "symbol"], how="left", validate="1:1")
        )
        fields = frame.select(module.CONTROL, module.CANDIDATE)
        if scored is None:
            scored = frame.select("date", "symbol", module.CONTROL, module.CANDIDATE)
        else:
            if not scored.select("date", "symbol", CONTROL).equals(
                frame.select("date", "symbol", module.CONTROL).rename({module.CONTROL: CONTROL})
            ):
                raise RuntimeError(f"R714 common control differs after {key} scoring")
            scored = scored.join(
                frame.select("date", "symbol", module.CANDIDATE),
                on=["date", "symbol"],
                how="left",
                validate="1:1",
            )
        if fields.height != frame.height:
            raise RuntimeError("R714 scoring changed the stock-date axis")
        candidate_fields.append(module.CANDIDATE)
    if scored is None:
        raise RuntimeError("R714 no candidate scoring modules")
    score_fields = [CONTROL, *candidate_fields]
    scored = scored.select("date", "symbol", *score_fields).sort("date", "symbol")
    return scored, {
        "cash_quality": cash_diagnostics,
        "score_fields": score_fields,
        "candidate_fields": dict(zip(CANDIDATES, candidate_fields, strict=True)),
    }


def _prepare_loaded(scores: pl.DataFrame) -> dict[str, Any]:
    data = base()
    p5 = data["p5"]
    score_fields = [CONTROL, *[modules()[key].CANDIDATE for key in CANDIDATES]]
    originals = dict(data["prepared_by_window"])
    for fold in r654._folds():
        originals[fold["id"]] = r654._r644()._r578()._prepare(
            data["runtime_fixed"],
            data["service"],
            data["panel"],
            fold["start"],
            fold["end"],
        )
    prepared: dict[str, Any] = {}
    previews: dict[str, Any] = {}
    bindings: dict[str, dict[str, str]] = {}
    for window, original in originals.items():
        item = p5._extend_prepared_with_panel(original, scores, score_fields)
        prepared[window] = item
        previews[window] = r630._prepared_preview(item)
        bindings[window] = {
            field: r630.array_digest(item.market_data.fields[field]) for field in score_fields
        }
    from tivelo_backtest.legacy import simulator

    current = r710.runtime.runtime_version()
    implementation = Path(simulator.__file__).resolve()
    runtime_binding = dict(
        files=current["code_files"],
        required_files=[
            "backtest/engine.py",
            "backtest/strategy.py",
            "backtest/matrix.py",
            "strategy/engine.py",
            "strategy/scoring.py",
        ],
        score_weight_implementation={
            "path": r710.runtime.SCORE_WEIGHT_IMPLEMENTATION,
            "sha256": r710.runtime.sha256(implementation),
        },
        **{
            key: current[key]
            for key in ("code_sha256", "application", "python", "polars", "numpy")
        },
    )
    return {
        **data,
        "root": ROOT,
        "panel": scores,
        "prepared_by_window": prepared,
        "prepared_matrix": previews,
        "score_binding": bindings,
        "current_runtime_binding": runtime_binding,
    }


def load_versions() -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """Build old and new score panels and prepare both without running returns."""
    old_work, _ = _work_panel(old=True)
    new_work, _ = _work_panel(old=False)
    old_scores, _ = _score_panel(old_work)
    new_scores, diagnostics = _score_panel(new_work)
    return (
        _prepare_loaded(old_scores),
        _prepare_loaded(new_scores),
        diagnostics,
    )


def _changed(old: pl.Series, new: pl.Series) -> pl.Expr:
    old_clean, new_clean = old.fill_nan(None), new.fill_nan(None)
    return (old_clean != new_clean).fill_null(False) | (
        old_clean.is_not_null() & new_clean.is_not_null() & ((old - new).abs() > 1e-12)
    )


def score_impact(old: pl.DataFrame, new: pl.DataFrame) -> dict[str, Any]:
    """Compare old/new score values and the pre-industry top-20 eligible set."""
    joined = old.join(new, on=["date", "symbol"], suffix="_new", validate="1:1")
    fields = [CONTROL, *[modules()[key].CANDIDATE for key in CANDIDATES]]
    result: dict[str, Any] = {}
    for field in fields:
        newer = field + "_new"
        changed = joined.filter(_changed(pl.col(field), pl.col(newer)))
        result[field] = {
            "changed_rows": changed.height,
            "dates": changed["date"].n_unique(),
            "symbols": changed["symbol"].n_unique(),
            "max_abs_delta": float(
                joined.select((pl.col(field) - pl.col(newer)).abs().max()).item() or 0.0
            ),
        }

        def selected(frame: pl.DataFrame, field: str = field) -> pl.DataFrame:
            ordered = frame.filter(pl.col(field).is_not_null() & pl.col(field).is_finite()).sort(
                ["date", field, "symbol"],
                descending=[False, True, False],
            )
            return ordered.filter(
                (pl.col(field) >= 70.0)
                & (pl.col(field).rank("ordinal", descending=True).over("date") <= 20)
            ).select("date", "symbol")

        old_set = selected(old).with_columns(pl.lit(True).alias("_old"))
        new_set = selected(new).with_columns(pl.lit(True).alias("_new"))
        delta = old_set.join(
            new_set, on=["date", "symbol"], how="full", coalesce=True
        ).filter(pl.col("_old").is_null() != pl.col("_new").is_null())
        result[field]["top20_threshold_membership_changes"] = delta.height
        result[field]["top20_threshold_change_dates"] = delta["date"].n_unique()
        windows: dict[str, Any] = {}
        for name, item in r710.runtime.ALL_WINDOWS.items():
            start, end = item["start"], item["end"]
            scoped = joined.filter(pl.col("date").is_between(start, end))
            ranked = scoped.with_columns(
                pl.col(field).rank("average", descending=True).over("date").alias("_old_rank"),
                pl.col(newer).rank("average", descending=True).over("date").alias("_new_rank"),
            )
            rank_changed = ranked.filter(
                (pl.col("_old_rank").fill_nan(None) != pl.col("_new_rank").fill_nan(None)).fill_null(
                    False
                )
                | (
                    (pl.col("_old_rank") - pl.col("_new_rank")).abs().fill_null(0.0) > 1e-12
                )
            )
            both = scoped.filter(
                pl.col(field).is_not_null()
                & pl.col(newer).is_not_null()
                & pl.col(field).is_finite()
                & pl.col(newer).is_finite()
            )
            windows[name] = {
                "changed_rows": scoped.filter(_changed(pl.col(field), pl.col(newer))).height,
                "rank_changed_rows": rank_changed.height,
                "max_abs_delta": float(
                    both.select((pl.col(field) - pl.col(newer)).abs().max()).item() or 0.0
                ),
            }
        result[field]["windows"] = windows
    return result


def _verified_json(path: Path) -> tuple[str, dict[str, Any]]:
    digest = r710.runtime.verify_sidecar(path)
    return digest, json.loads(path.read_bytes())


@cache
def historical_results() -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for key, round_id in zip(CANDIDATES, (710, 711, 712, 713), strict=True):
        paths = sorted((ROOT / "data/factor_research/research").glob(f"r{round_id}_*_result.json"))
        if len(paths) != 1:
            raise RuntimeError(f"R714 expected one R{round_id} result")
        digest, result = _verified_json(paths[0])
        out[key] = {"path": paths[0], "sha256": digest, "result": result}
    return out


def formal_rows() -> list[tuple[str, dict[str, Any]]]:
    """The 60-run grid: one shared 12-run control and four 12-run candidates."""
    rows: list[tuple[str, dict[str, Any]]] = []
    control_rows = [
        row
        for row in modules()["r710"].run_rows()
        if row["variant"] == modules()["r710"].CONTROL
    ]
    rows.extend(("control", row) for row in control_rows)
    for key, module in modules().items():
        rows.extend(
            (key, row)
            for row in module.run_rows()
            if row["variant"] == module.CANDIDATE
        )
    keys = [(key, row["variant"], row["window"], row["cost"]) for key, row in rows]
    if len(rows) != 60 or len(set(keys)) != 60:
        raise RuntimeError("R714 run grid is not the expected 60 unique paths")
    return rows


def config_grid(loaded: dict[str, Any]) -> list[dict[str, Any]]:
    grid = []
    for key, row in formal_rows():
        module = modules()["r710" if key == "control" else key]
        digest = module.config_digest(loaded, row)
        grid.append(
            {
                "candidate": key,
                "variant": row["variant"],
                "window": row["window"],
                "cost": row["cost"],
                "config_sha256": digest,
            }
        )
    return grid


def strategy_entry_impact(
    old_loaded: dict[str, Any], new_loaded: dict[str, Any]
) -> dict[str, Any]:
    """Compare the actual threshold/rank/industry-cap entry signals used by execution."""
    from app.backtest.matrix import apply_time_masks, slice_signal_matrix
    from app.strategy.research.factor_rank_research import FactorRankResearchMatrixStrategy

    strategy = FactorRankResearchMatrixStrategy()
    rows: list[dict[str, Any]] = []
    for key, row in formal_rows():
        module = modules()["r710" if key == "control" else key]
        _, old_binding = module.execution(old_loaded, row)
        _, new_binding = module.execution(new_loaded, row)
        def executable_signals(binding: dict[str, Any]) -> Any:
            prepared = binding["prepared"]
            signals = strategy.compute_signals(
                prepared.market_data, binding["config"].params
            )
            start, stop = prepared.start_id, prepared.stop_id
            sliced = slice_signal_matrix(signals, start, stop)
            return apply_time_masks(
                sliced,
                prepared.entry_time_mask[start:stop],
                prepared.exit_time_mask[start:stop],
            )

        old_signals = executable_signals(old_binding)
        new_signals = executable_signals(new_binding)
        if old_signals.entry.shape != new_signals.entry.shape:
            raise RuntimeError("R714 strategy signal shape changed")
        changed_entry = old_signals.entry != new_signals.entry
        changed_exit = old_signals.exit != new_signals.exit
        changed = changed_entry | changed_exit
        rows.append(
            {
                "candidate": key,
                "variant": row["variant"],
                "window": row["window"],
                "cost": row["cost"],
                "changed_entries": int(changed_entry.sum()),
                "changed_exits": int(changed_exit.sum()),
                "changed_dates": int(np.any(changed, axis=1).sum()),
                "changed_symbols": int(np.any(changed, axis=0).sum()),
                "old_entries": int(old_signals.entry.sum()),
                "new_entries": int(new_signals.entry.sum()),
            }
        )
    return {
        "paths": rows,
        "changed_paths": sum(
            item["changed_entries"] > 0 or item["changed_exits"] > 0 for item in rows
        ),
        "changed_entries": sum(item["changed_entries"] for item in rows),
        "changed_exits": sum(item["changed_exits"] for item in rows),
    }


def design_check(old_loaded: dict[str, Any], new_loaded: dict[str, Any]) -> dict[str, Any]:
    old_grid, new_grid = config_grid(old_loaded), config_grid(new_loaded)
    if old_grid != new_grid:
        raise RuntimeError("R714 execution configuration changed with the financial repair")
    old_results = historical_results()
    for item in new_grid:
        source = "r710" if item["candidate"] == "control" else item["candidate"]
        result = old_results[source]["result"]
        matches = [
            row
            for row in result["metrics"]["runs"]
            if row["variant"] == item["variant"]
            and row["window"] == item["window"]
            and row["cost"] == item["cost"]
        ]
        if len(matches) != 1:
            raise RuntimeError("R714 historical run row missing or duplicated")
        if item["config_sha256"] != _historical_config_sha256(source, matches[0]):
            raise RuntimeError("R714 old configuration differs from frozen preregistration")
    for source in CANDIDATES:
        result_path = historical_results()[source]["path"]
        prereg_path = result_path.with_name(
            result_path.name.replace("_result.json", "_preregistration.json")
        )
        _, prereg = _verified_json(prereg_path)
        frozen = prereg["parameters"]["prepared_matrix_binding"]
        if frozen["windows"] != old_loaded["prepared_matrix"]:
            raise RuntimeError("R714 old prepared market windows differ from frozen evidence")
        module = modules()[source]
        for window, values in old_loaded["score_binding"].items():
            if (
                values[CONTROL] != frozen["score_binding"][window][module.CONTROL]
                or values[module.CANDIDATE]
                != frozen["score_binding"][window][module.CANDIDATE]
            ):
                raise RuntimeError("R714 old score binding differs from frozen evidence")
    impact = score_impact(old_loaded["panel"], new_loaded["panel"])
    entry_impact = strategy_entry_impact(old_loaded, new_loaded)
    return {
        "status": "pass",
        "run_count": len(new_grid),
        "control_runs": 12,
        "candidate_runs": 48,
        "configs_unchanged": True,
        "score_impact": impact,
        "strategy_entry_impact": entry_impact,
        "score_fingerprint": canonical_sha256(new_loaded["score_binding"]),
    }



LIMITS = [
    "固定当前 283 只，存在幸存者、重复选择和财务修订偏差；只作本地历史诊断，不声称独立样本外有效。",
    "财务公告日缺失或超出法定期限时沿用共享模块的保守回退；本地快照不是完整历史修订库。",
    "R710–R713 的原始候选信号、方向、权重和窗口保持原定义；R713 仍与现金质量同轴。",
    "旧、新评分在同一行情、原始信号和执行配置上比较。旧回放只验证旧交易摘要，不形成新的收益结论。",
    "验证期已被历史研究反复使用。训练选择、验证确认及连续、近期、全期披露保持原规则。",
    "只做本地历史研究，不联网、不调度、不加杠杆、不做空、不下单、不激活组合。",
]


@cache
def _verified_template() -> dict[str, Any]:
    _, template = _verified_json(r710.PREREG)
    return json.loads(json.dumps(template, ensure_ascii=False))


def _data_hashes() -> dict[str, str]:
    from datetime import date

    data = base()
    template = _verified_template()["input_hashes"]
    frozen_windows = _verified_template()["parameters"]["prepared_matrix_binding"]["windows"]
    snapshot = r630._snapshot_binding(ROOT, data["universe"], data["prepared_matrix"])
    hashes = {
        "current_members": str(snapshot["current_members"]["sha256"]),
        "industry": str(snapshot["industry_sha256"]),
        "membership": str(snapshot["membership_sha256"]),
        "v3_timeseries": str(snapshot["v3_timeseries"]["sha256"]),
        "kline_daily_enriched_full": str(snapshot["kline_daily_enriched_full"]["sha256"]),
        "kline_daily_enriched_through_2026_11_05": str(
            snapshot["kline_daily_enriched_through_2026_11_05"]["sha256"]
        ),
    }
    for window, item in snapshot["kline_daily_enriched_windows"].items():
        hashes[f"kline_daily_enriched_window_{window}"] = str(item["sha256"])
    for fold in r654._folds():
        preview = frozen_windows[fold["id"]]
        item = r630.tree_hash(
            r630.KLINE,
            date.fromisoformat(str(preview["start"])),
            fold["end"],
        )
        hashes[f"kline_daily_enriched_window_{fold['id']}"] = str(item["sha256"])
    for table in ("balance_sheet", "cash_flow", "income", "metrics"):
        relative = f"data/financials/{table}/part.parquet"
        hashes[relative] = sha256(ROOT / relative)
    fixed_raw_signals()
    hashes.update(RAW_SIGNAL_EVIDENCE)
    hashes["benchmark_binding"] = canonical_sha256(
        r708.previous._benchmark_binding(data["service"])
    )
    for key, value in hashes.items():
        if key in template and template[key] != value:
            raise RuntimeError(f"R714 input changed from frozen source: {key}")
    return hashes

def _code_hashes() -> dict[str, str]:
    runtime_binding = r710.runtime.runtime_version()
    hashes = {
        "runtime_" + key.replace("/", "_").replace(".", "_"): value
        for key, value in runtime_binding["code_files"].items()
    }
    for path in (
        RUNNER,
        PLAN,
        "backend/tests/test_research_r714_financial_correction_replay.py",
        "backend/app/backtest/fundamentals.py",
        "backend/app/factor_research/financial_pit.py",
        "backend/app/factor_research/extended_parameter_data.py",
        "backend/app/factors/registry.py",
        "scripts/research_r630_fixed_current_universe_evaluation.py",
        "scripts/research_r654_high_return_residual_composition.py",
        "scripts/research_r657a_k6_cash_quality.py",
        "scripts/research_r708_margin_flow.py",
        "scripts/research_r710_opening_retest.py",
        "scripts/research_r711_holder_retention.py",
        "scripts/research_r712_analyst_retention.py",
        "scripts/research_r713_accrual_retest.py",
    ):
        hashes[path] = sha256(ROOT / path)
    return hashes


def _old_replay_binding() -> list[dict[str, Any]]:
    results = historical_results()
    rows: list[dict[str, Any]] = []
    for key, row in formal_rows():
        source = "r710" if key == "control" else key
        result = results[source]["result"]
        matches = [
            item
            for item in result["metrics"]["runs"]
            if item["variant"] == row["variant"]
            and item["window"] == row["window"]
            and item["cost"] == row["cost"]
        ]
        if len(matches) != 1:
            raise RuntimeError("R714 historical replay row missing or duplicated")
        item = matches[0]
        rows.append(
            {
                "candidate": key,
                "source": source,
                "source_result_sha256": results[source]["sha256"],
                "variant": item["variant"],
                "window": item["window"],
                "cost": item["cost"],
                "run_id": item["run_id"],
                "manifest_sha256": item["manifest_sha256"],
                "curve_sha256": item["curve_sha256"],
                "trades_sha256": item["trades_sha256"],
                "config_sha256": _historical_config_sha256(source, item),
            }
        )
    if len(rows) != 60:
        raise RuntimeError("R714 old replay binding is incomplete")
    return rows


def preregistration_payload(
    old_loaded: dict[str, Any] | None = None,
    new_loaded: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if old_loaded is None or new_loaded is None:
        old_loaded, new_loaded, _ = load_versions()
    check = design_check(old_loaded, new_loaded)
    template = _verified_template()
    rows = formal_rows()
    configs = config_grid(new_loaded)
    historical = historical_results()
    result_hashes = {key: item["sha256"] for key, item in historical.items()}
    input_hashes = {
        **_data_hashes(),
        **_code_hashes(),
        "old_fundamentals_git_blob_sha256": OLD_SHA256,
        "new_fundamentals_file_sha256": NEW_SHA256,
    }
    for key, item in historical.items():
        input_hashes[key + "_result"] = item["sha256"]
        input_hashes[key + "_preregistration"] = r710.runtime.verify_sidecar(
            item["path"].with_name(
                item["path"].name.replace("_result.json", "_preregistration.json")
            )
        )
    parameters = {
        "plan": PLAN,
        "portfolio_binding_required": True,
        "source_results": result_hashes,
        "control_variant": CONTROL,
        "control_rule": (
            "R659A p10/c3 with macro off and EP off; 13 effective core ranks equal weight; "
            "cash-quality residual rank against core_score/100 with weight 0.25"
        ),
        "candidate_bindings": {
            key: {
                **module.engine.candidate_spec(),
                "historical_round": "R" + key[1:],
                "historical_result_sha256": result_hashes[key],
            }
            for key, module in modules().items()
        },
        "windows": r710.runtime.ALL_WINDOWS,
        "run_budget": {
            "new": 60,
            "reuse": 0,
            "runs": [
                {**row, "candidate": key}
                for key, row in rows
            ],
        },
        "execution_config_sha256": [item["config_sha256"] for item in configs],
        "score_diagnostics": {
            "score_values": check["score_impact"],
            "strategy_entries": check["strategy_entry_impact"],
        },
        "score_fingerprint": check["score_fingerprint"],
        "prepared_matrix_binding": {
            "windows": new_loaded["prepared_matrix"],
            "score_binding": new_loaded["score_binding"],
        },
        "runtime_code_binding": new_loaded["current_runtime_binding"],
        "selection_protocol": {
            key: module.selection_protocol() for key, module in modules().items()
        },
        "standard_validation": modules()["r710"].adapter.VALIDATION,
        "bootstrap": template["parameters"]["bootstrap"],
        "old_replay_binding": _old_replay_binding(),
        "financial_correction": {
            "old_revision": OLD_REV,
            "old_sha256": OLD_SHA256,
            "new_sha256": NEW_SHA256,
            "change_scope": "latest visible report period and consecutive TTM components",
        },
    }
    plan = template
    plan.update(
        research_id=RESEARCH_ID,
        research_type=RESEARCH_TYPE,
        study_scope="research_only",
        runner=RUNNER,
        runner_sha256=sha256(ROOT / RUNNER),
        input_hashes=input_hashes,
        question="统一财务计算后，当前静态对照和 R710–R713 候选的评分、交易与成本后收益如何变化？",
        hypothesis=(
            "修复会改变部分现金质量、现金质量残差及 R713 应计值；同条件重测后重新确定唯一当前对照，"
            "并以原训练和验证规则判断四个候选是否仍获支持。"
        ),
        parameters=parameters,
        sample={
            "fixed_symbols": 283,
            "survivorship_bias": True,
            "historical_pit_claim": False,
            "cutoff": CUTOFF,
        },
        gates={
            "known_limits": LIMITS,
            "selection": {key: module.selection_protocol() for key, module in modules().items()},
            "formal_chain": {"new_runs": 60, "reuse": 0},
            "active_version": None,
        },
        falsification_checks=[
            "旧配置或旧交易摘要不能精确复原则停止，不解释修复影响。",
            "训练两项增量未同时严格为正则候选不入选。",
            "入选后验证年化超额及相对新对照增量均为正才作历史确认。",
            "分数变化只作范围证据；没有成交和净值证据时不得声称收益改变。",
        ],
        output_policy=r710.runtime.output_policy(),
        created_at=datetime.now().astimezone().isoformat(timespec="seconds"),
    )
    return r710.prior.ResearchPreregistration.model_validate(plan).model_dump(mode="json")


def freeze_preregistration() -> None:
    raw = (
        json.dumps(
            preregistration_payload(),
            ensure_ascii=False,
            sort_keys=True,
            indent=2,
            allow_nan=False,
        )
        + "\n"
    ).encode()
    r710.source.engine._write_immutable(PREREG, raw)


def _historical_config_sha256(source: str, row: dict[str, Any]) -> str:
    result_path = historical_results()[source]["path"]
    prereg_path = result_path.with_name(
        result_path.name.replace("_result.json", "_preregistration.json")
    )
    _, prereg = _verified_json(prereg_path)
    rows = prereg["parameters"]["run_budget"]["runs"]
    hashes = prereg["parameters"]["execution_config_sha256"]
    matches = [
        digest
        for item, digest in zip(rows, hashes, strict=True)
        if item["variant"] == row["variant"]
        and item["window"] == row["window"]
        and item["cost"] == row["cost"]
    ]
    if len(matches) != 1:
        raise RuntimeError("R714 historical configuration missing or duplicated")
    return str(matches[0])


def _public_row(source: str, row: dict[str, Any]) -> dict[str, Any]:
    result = historical_results()[source]["result"]
    matches = [
        item
        for item in result["metrics"]["runs"]
        if item["variant"] == row["variant"]
        and item["window"] == row["window"]
        and item["cost"] == row["cost"]
    ]
    if len(matches) != 1:
        raise RuntimeError("R714 historical public run missing or duplicated")
    return matches[0]


def _same_profile(actual: dict[str, Any], expected: dict[str, Any]) -> bool:
    return actual == expected

def replay_old(loaded: dict[str, Any]) -> dict[tuple[str, str, str, str], dict[str, Any]]:
    """Reconstruct old trades under the same engine and verify frozen hashes."""
    benchmark = r710.runtime.base._r644()._r554()
    loaded.update(
        hs300=benchmark._load_hs300_returns(loaded["service"]),
        equal_weight=benchmark._load_equal_weight_returns(loaded["candidate_panel"]),
    )
    runs: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    for key, row in formal_rows():
        module = modules()["r710" if key == "control" else key]
        source = "r710" if key == "control" else key
        expected = _public_row(source, row)
        _, binding = module.execution(loaded, row)
        digest = module.config_digest(loaded, row)
        if digest != _historical_config_sha256(source, expected):
            raise RuntimeError("R714 old configuration differs from frozen evidence")
        result = loaded["service"].run(binding["config"], prepared=binding["prepared"])
        if result.error:
            raise RuntimeError(f"R714 old replay failed: {key}|{row['window']}|{row['cost']}")
        curve = list(result.equity_curve)
        trades = [
            trade if isinstance(trade, dict) else loaded["service"]._trade_to_dict(trade)
            for trade in result.trades
        ]
        if (
            r710.runtime.canonical_sha256(curve) != expected["curve_sha256"]
            or r710.runtime.canonical_sha256(trades) != expected["trades_sha256"]
        ):
            raise RuntimeError("R714 old replay did not reproduce frozen curve and trades")
        profile = r708.aligned_profile({"curve": curve, "trades": trades}, loaded["hs300"])
        if not _same_profile(profile, expected["profile"]):
            raise RuntimeError("R714 old replay profile differs from frozen result")
        runs[(key, row["variant"], row["window"], row["cost"])] = {
            "curve": curve,
            "trades": trades,
            "profile": profile,
            "run_id": expected["run_id"],
        }
    if len(runs) != 60:
        raise RuntimeError("R714 old replay grid is incomplete")
    return runs


def run_new(loaded: dict[str, Any]) -> dict[tuple[str, str, str, str], dict[str, Any]]:
    """Run the 60 preregistered corrected-scoring formal paths."""
    benchmark = r710.runtime.base._r644()._r554()
    loaded.update(
        hs300=benchmark._load_hs300_returns(loaded["service"]),
        equal_weight=benchmark._load_equal_weight_returns(loaded["candidate_panel"]),
    )
    runs: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    for key, row in formal_rows():
        module = modules()["r710" if key == "control" else key]
        arm, binding = module.execution(loaded, row)
        run = arm._formal_run(loaded, row, binding)
        run["source"] = f"R714 corrected financial scoring: {key}"
        profile = r708.aligned_profile(run, loaded["hs300"])
        run["metrics"] = {
            "excess_hs300_annual": profile["annualized_excess"],
            "excess_sharpe": profile["excess_sharpe"],
        }
        run["stats"].update(
            total_return=profile["total_return"],
            annual_return=profile["annualized_return"],
            max_drawdown=profile["max_drawdown"],
        )
        run["profile"] = profile
        runs[(key, row["variant"], row["window"], row["cost"])] = run
    if len(runs) != 60 or len({run["run_id"] for run in runs.values()}) != 60:
        raise RuntimeError("R714 new formal run grid is incomplete")
    return runs


def _profile_delta(old: dict[str, Any], new: dict[str, Any]) -> dict[str, float | None]:
    return r710.profile_delta(old, new)


def analyse(
    old_runs: dict[tuple[str, str, str, str], dict[str, Any]],
    new_runs: dict[tuple[str, str, str, str], dict[str, Any]],
    score_diagnostics: dict[str, Any],
) -> tuple[dict[str, Any], list[tuple[str, bytes]]]:
    """Compare old/new paths and run each candidate against the one new control."""
    profile_changes: list[dict[str, Any]] = []
    trade_changes: list[dict[str, Any]] = []
    trade_details: list[dict[str, Any]] = []
    for key, row in formal_rows():
        run_key = (key, row["variant"], row["window"], row["cost"])
        old, new = old_runs[run_key], new_runs[run_key]
        profile_changes.append(
            {
                "candidate": key,
                "variant": row["variant"],
                "window": row["window"],
                "cost": row["cost"],
                "old_profile": old["profile"],
                "new_profile": new["profile"],
                "delta": _profile_delta(old["profile"], new["profile"]),
            }
        )
        summary, details = r710.trade_changes(new, old["trades"], new["trades"])
        trade_changes.append(
            {
                "candidate": key,
                "variant": row["variant"],
                "window": row["window"],
                "cost": row["cost"],
                **summary,
            }
        )
        trade_details.extend(details)

    selections: dict[str, Any] = {}
    pair_deltas: dict[str, list[dict[str, Any]]] = {}
    validation: dict[str, Any] = {}
    standard: dict[str, Any] = {}
    attachments: list[tuple[str, bytes]] = []
    control_runs = {
        (row["window"], row["cost"]): new_runs[( "control", row["variant"], row["window"], row["cost"])]
        for row in modules()["r710"].run_rows()
        if row["variant"] == modules()["r710"].CONTROL
    }
    for key, module in modules().items():
        pair: dict[str, dict[str, Any]] = {}
        for row in module.run_rows():
            if row["variant"] == module.CONTROL:
                pair[f"{module.CONTROL}|{row['window']}|{row['cost']}"] = control_runs[
                    (row["window"], row["cost"])
                ]
            else:
                pair[f"{module.CANDIDATE}|{row['window']}|{row['cost']}"] = new_runs[
                    (key, module.CANDIDATE, row["window"], row["cost"])
                ]
        pair_deltas[key] = [
            {
                "window": row["window"],
                "cost": row["cost"],
                "delta": _profile_delta(
                    control_runs[(row["window"], row["cost"])]["profile"],
                    new_runs[(key, module.CANDIDATE, row["window"], row["cost"])]["profile"],
                ),
            }
            for row in module.run_rows()
            if row["variant"] == module.CANDIDATE
        ]
        point = module.engine.aggregate_fold_point(pair)
        selected = module.adapter.select_candidate_increment(point)
        confirmed = module.engine.validation_confirmation(selected, pair)
        adapter = r708.history._private_adapter()
        adapter.PREFIX = f"{PREFIX}_{key}"
        adapter.VARIANTS = module.engine.VARIANTS
        adapter.engine = module.engine
        adapter.selection_protocol = module.selection_protocol
        receipt, extra = adapter._analysis(pair, selected)
        selections[key] = selected
        validation[key] = confirmed
        standard[key] = receipt
        attachments.extend(extra)

    csv_name = PREFIX + "_trade_changes.csv"
    csv_data = r710.trade_csv(trade_details)
    attachments.append((csv_name, csv_data))
    metrics = {
        "score_impact": score_diagnostics,
        "profile_changes": profile_changes,
        "trade_changes": trade_changes,
        "selections": selections,
        "pair_deltas": pair_deltas,
        "validation_confirmation": validation,
        "standard_validation": _combine_standard_validation(standard),
        "standard_validation_candidates": standard,
        "current_control": {
            "variant": CONTROL,
            "full_2x": control_runs[("full", "2x")]["profile"],
        },
    }
    return metrics, attachments


def _combine_standard_validation(receipts: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Keep one valid envelope while retaining each candidate receipt in full."""
    combined = json.loads(json.dumps(next(iter(receipts.values())), ensure_ascii=False))
    artifacts: dict[tuple[str, str], dict[str, Any]] = {}
    for receipt in receipts.values():
        for item in receipt.get("artifacts") or []:
            artifacts[(str(item.get("path")), str(item.get("sha256")))] = item
    combined["artifacts"] = list(artifacts.values())
    grids: dict[str, dict[str, Any]] = {}
    for receipt in receipts.values():
        for item in (receipt.get("parameter_mc") or {}).get("grid") or []:
            grids[str(item.get("parameter"))] = item
    if grids and isinstance(combined.get("parameter_mc"), dict):
        combined["parameter_mc"]["grid"] = list(grids.values())
    combined["candidate_receipts"] = receipts
    return combined

def _report(metrics: dict[str, Any]) -> str:
    control = metrics["current_control"]["full_2x"]
    lines = [
        "# R714 财务口径修复后的同条件重放",
        "",
        "固定 R630 的 283 只股票。只改变阶段 02–03 已确认的财务计算；60 条新路径与旧配置逐条一致，60 条旧回放均复现冻结曲线和交易摘要。",
        "",
        f"修复后静态对照 2x 全期：年化 {control['annualized_return']:.2%}，年化超额 {control['annualized_excess']:.2%}，最大回撤 {control['max_drawdown']:.2%}。",
        "",
        "## 候选相对同一新对照",
        "",
        "|候选|训练选择|验证确认|全期 2x 年化超额差|最大回撤差|",
        "|---|---|---|---:|---:|",
    ]
    for key, selected in metrics["selections"].items():
        validation = metrics["validation_confirmation"][key]
        full = next(
            row
            for row in metrics["pair_deltas"][key]
            if row["window"] == "full" and row["cost"] == "2x"
        )
        lines.append(
            "|"
            + "|".join(
                [
                    key.upper(),
                    str(selected.get("selection_eligible")),
                    str(validation.get("validation_confirmed")),
                    f"{full['delta']['annualized_excess']:+.2%}",
                    f"{full['delta']['max_drawdown']:+.2%}",
                ]
            )
            + "|"
        )
    lines.extend(["", "## 限制", "", *["- " + item for item in LIMITS], ""])
    return "\n".join(lines)


def study(old_loaded: dict[str, Any], new_loaded: dict[str, Any], frozen: dict[str, Any], digest: str) -> Any:
    old_runs = replay_old(old_loaded)
    new_runs = run_new(new_loaded)
    metrics, attachments = analyse(old_runs, new_runs, frozen["parameters"]["score_diagnostics"])
    metrics["design"] = frozen["parameters"]
    public = []
    for key, row in formal_rows():
        run = new_runs[(key, row["variant"], row["window"], row["cost"])]
        public.append(
            {
                **row,
                "candidate": key,
                **{
                    name: run[name]
                    for name in (
                        "run_id",
                        "manifest_path",
                        "manifest_sha256",
                        "formal_evidence",
                        "profile",
                    )
                },
                "curve_sha256": r710.runtime.canonical_sha256(run["curve"]),
                "trades_sha256": r710.runtime.canonical_sha256(run["trades"]),
            }
        )
    metrics["runs"] = public
    result = r708.engine.ResearchResultEnvelope(
        research_id=RESEARCH_ID,
        research_type=RESEARCH_TYPE,
        runner=RUNNER,
        runner_sha256=frozen["runner_sha256"],
        preregistration_sha256=digest,
        generated_at=datetime.now().astimezone(),
        conclusion="diagnostic_only",
        metrics=metrics,
        gate_results={
            "new_formal_run_count": 60,
            "exact_old_replays": 60,
            "configs_unchanged": True,
            "current_control_variant": CONTROL,
            "active_version": None,
            "selected": {
                key: value.get("selected_variant")
                for key, value in metrics["selections"].items()
            },
            "validation_confirmed": {
                key: value.get("validation_confirmed")
                for key, value in metrics["validation_confirmation"].items()
            },
        },
        source_result_hashes=list(frozen["parameters"]["source_results"].values()),
        known_limits=LIMITS,
        negative_knowledge=[
            "财务口径修复后，训练未入选、验证未确认或回撤较高仍保留完整结果，不据此删除因子或增加机械淘汰条件。"
        ],
        output_policy=r710.runtime.output_policy(),
    )
    return r708.engine.publish_research_artifacts(
        ROOT / "data",
        preregistration_path=PREREG,
        result=result,
        markdown=_report(metrics),
        operation=PREFIX + "_published",
        attachments=attachments,
    )


def verify_frozen() -> tuple[dict[str, Any], str]:
    digest = r710.runtime.verify_sidecar(PREREG)
    frozen = json.loads(PREREG.read_bytes())
    return frozen, digest

def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--impact-check", action="store_true")
    group.add_argument("--design-check", action="store_true")
    group.add_argument("--freeze-preregistration", action="store_true")
    group.add_argument("--preflight", action="store_true")
    group.add_argument("--run", action="store_true")
    args = parser.parse_args(argv)
    if args.run and any(
        PREREG.with_name(PREFIX + suffix).exists()
        for suffix in ("_result.json", "_attempt.json")
    ):
        raise FileExistsError("R714 already has a result or attempt")
    old_loaded, new_loaded, diagnostics = load_versions()
    if args.freeze_preregistration:
        freeze_preregistration()
        print(RESEARCH_ID, PREREG)
        return
    if args.preflight or args.run:
        frozen, digest = verify_frozen()
        current = preregistration_payload(old_loaded, new_loaded)
        if {**current, "created_at": frozen["created_at"]} != frozen:
            raise ValueError("R714 binding drift")
        if args.preflight:
            print(RESEARCH_ID, digest, "preflight pass")
            return
        publication = study(old_loaded, new_loaded, frozen, digest)
        print(publication.ledger_record_id, publication.result_sha256)
        return
    if args.impact_check:
        print(
            json.dumps(
                score_impact(old_loaded["panel"], new_loaded["panel"]),
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
        )
        return
    print(
        json.dumps(
            {
                **design_check(old_loaded, new_loaded),
                "score_fields": diagnostics["score_fields"],
                "candidate_fields": diagnostics["candidate_fields"],
            },
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
