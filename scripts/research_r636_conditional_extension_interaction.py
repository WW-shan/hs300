#!/usr/bin/env python3
"""R636: 宏观门控 × 扩展评分交互验证（固定当前成分池）。

纯历史 diagnostic_simulation。复用 R630 的固定 283 只当前成分池、prepared
matrix、四窗口、执行参数、manifest/证据绑定，以及 R578 的 73-pair 宏观门控
原样语义；只替换底层因子评分输入：

- static13_control：R630 static_equal 原样（13 因子 core_score）；
- conditional_ep：R578 门控作用于 13 核心因子，uf_ep_roe_pb 作为无 pair 的
  常开成员进入底层等权 composite；
- conditional_log_amount：同上，log_amount（R634A 冻结 sign=-1）作为常开成员；
- conditional_ep_log_amount：13 核心 + EP + log_amount 的 15 因子等权 composite
  再叠加同一宏观门控。

不采集、不同步、不定时、不联网、不生成订单或 active version。
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import sys
import time
import traceback
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

from app.factor_research.locking import FileLockUnavailableError  # noqa: E402
from app.factor_research.research_contract import (  # noqa: E402
    ResearchPreregistration,
    ResearchResultEnvelope,
    publish_research_artifacts,
)
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
)
from app.research.gate_policy_excess import evaluate_gate_policy_excess  # noqa: E402
from app.strategy.scoring import materialize_scoring_columns  # noqa: E402

RESEARCH_TYPE = "diagnostic_simulation"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/"
    "r636_conditional_extension_interaction_preregistration.json"
)


def _paths() -> dict[str, Path]:
    research = ROOT / "data" / "factor_research" / "research"
    return {
        "root": ROOT,
        "data": ROOT / "data",
        "research": research,
        "prereg": ROOT / RESEARCH_PREREGISTRATION,
        "result": research / "r636_conditional_extension_interaction_result.json",
        "markdown": research / "r636_conditional_extension_interaction_result.md",
        "attempt": research / "r636_attempt1_failure.json",
        "kline": ROOT / "data" / "kline_daily_enriched",
        "kline_raw": ROOT / "data" / "kline_daily",
        "v3": ROOT / "data" / "ext_data" / "alt_hs300_v3_2026_12_02" / "timeseries",
        "membership": research / "r526_unified_pit_bundle_window" / "daily_snapshots.parquet",
        "industry": research / "r526_unified_pit_bundle_window" / "industry_history.parquet",
        "current_members": ROOT / "data" / "hs300" / "current_members.json",
        "r630_prereg": research / "r630_fixed_current_universe_evaluation_preregistration.json",
        "r630_result": research / "r630_fixed_current_universe_evaluation_result.json",
        "r630_markdown": research / "r630_fixed_current_universe_evaluation_result.md",
        "r630_runner": ROOT / "scripts" / "research_r630_fixed_current_universe_evaluation.py",
        "r634a_prereg": research / "r634a_core_orthogonality_screen_preregistration.json",
        "r634a_result": research / "r634a_core_orthogonality_screen_result.json",
        "r634a_markdown": research / "r634a_core_orthogonality_screen_result.md",
        "r634a_runner": ROOT / "scripts" / "research_r634a_core_orthogonality_screen.py",
        "r635_prereg": research / "r635_core_extension_portfolio_preregistration.json",
        "r635_result": research / "r635_core_extension_portfolio_result.json",
        "r635_markdown": research / "r635_core_extension_portfolio_result.md",
        "r635_runner": ROOT / "scripts" / "research_r635_core_extension_portfolio.py",
        "r632b_prereg": research / "r632b_untested_factor_screen_preregistration.json",
        "r632b_result": research / "r632b_untested_factor_screen_result.json",
        "r632b_markdown": research / "r632b_untested_factor_screen_result.md",
        "r632b_runner": ROOT / "scripts" / "research_r632b_untested_factor_screen.py",
        "amendment": research / "diagnostic_simulation_amendment_2026-11-24.json",
    }


def _constants() -> dict[str, Any]:
    return {
        "start": date(2022, 5, 5),
        "train_end": date(2024, 12, 31),
        "validation_start": date(2025, 1, 1),
        "validation_end": date(2025, 10, 13),
        "recent_start": date(2025, 10, 14),
        "end": date(2026, 11, 5),
        "coverage_start": date(2022, 1, 5),
        "coverage_end": date(2024, 12, 31),
        "coverage_threshold": 0.95,
        "expected_fixed_symbols": 283,
        "expected_prepared_dates": {
            "full": 1169,
            "train": 725,
            "validation": 265,
            "recent": 338,
        },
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
        "variants": (
            "static13_control",
            "conditional_ep",
            "conditional_log_amount",
            "conditional_ep_log_amount",
        ),
        "conditional_variants": (
            "conditional_ep",
            "conditional_log_amount",
            "conditional_ep_log_amount",
        ),
        "score_fields": {
            "static13_control": "core_score",
            "conditional_ep": "r636_conditional_ep_score",
            "conditional_log_amount": "r636_conditional_log_amount_score",
            "conditional_ep_log_amount": "r636_conditional_ep_log_amount_score",
        },
        "extra_score_fields": (
            "r636_conditional_ep_score",
            "r636_conditional_log_amount_score",
            "r636_conditional_ep_log_amount_score",
        ),
        "min_active_factors": 2,
        "support_threshold": 0.5,
        "ep_factor_id": "uf_ep_roe_pb",
        "log_amount_factor_id": "log_amount",
        "ep_custom_file_sha256": "bc2b5cea6773c6eb336a2ae0a47725fdb38a7cc570c945f3597afaef3cfd5d19",
        "ep_definition_fingerprint": "sha256:93f5f75cd3abc3edff7570b4c6187f2622093570b10b1e28252a3a0ae65a1f5e",
        "log_amount_definition_fingerprint": "sha256:563f66b709fa3c82c9560d49ccdc6d2ba3e12b214c0e66ef96f7d6220b69628a",
        "log_amount_orientation_sign": -1,
        "log_amount_orientation_source": "train_sign",
    }


@lru_cache(maxsize=None)
def _load_module(name: str) -> Any:
    path = ROOT / "scripts" / f"{name}.py"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@lru_cache(maxsize=None)
def _r630() -> Any:
    return _load_module("research_r630_fixed_current_universe_evaluation")


@lru_cache(maxsize=None)
def _r632b() -> Any:
    return _load_module("research_r632b_untested_factor_screen")


@lru_cache(maxsize=None)
def _r634a() -> Any:
    return _load_module("research_r634a_core_orthogonality_screen")


@lru_cache(maxsize=None)
def _r635() -> Any:
    return _load_module("research_r635_core_extension_portfolio")


@lru_cache(maxsize=None)
def _r578() -> Any:
    return _r630().R578


@lru_cache(maxsize=None)
def _r554() -> Any:
    return _r630().R554


@lru_cache(maxsize=None)
def _r576() -> Any:
    return _load_module("research_r576_macro_conditional_ic")


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _canonical_sha256(value: Any) -> str:
    raw = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode()
    return hashlib.sha256(raw).hexdigest()


def verify_sidecar(path: Path) -> str:
    path = Path(path)
    sidecar = path.with_name(path.name + ".sha256")
    if not path.is_file() or not sidecar.is_file():
        raise FileNotFoundError(f"missing artifact or sidecar: {path}")
    parts = sidecar.read_text(encoding="ascii").strip().split()
    if len(parts) != 2 or parts[1] != path.name or parts[0] != sha256(path):
        raise RuntimeError(f"invalid sidecar: {sidecar}")
    return parts[0]


def _write_immutable(path: Path, raw: bytes) -> None:
    path = Path(path)
    if path.exists() or path.with_name(path.name + ".sha256").exists():
        raise FileExistsError(f"immutable research artifact already exists: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.unlink(missing_ok=True)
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


def _gate_definitions() -> dict[str, Any]:
    """R630/R578 的 15 个 gate 字段，beat 键改为 static13 对照语义。"""
    source = dict(_r630().GATE_DEFINITIONS)
    renames = {
        "full_beats_static_control": "full_beats_static13_control",
        "recent_beats_static_control": "recent_beats_static13_control",
        "validation_beats_static_control": "validation_beats_static13_control",
    }
    return {renames.get(key, key): value for key, value in source.items()}


def _mirror_gate_definitions() -> dict[str, Any]:
    """R630 镜像语义：static13 control 作 primary，conditional variant 作 control。"""
    primary = _gate_definitions()
    mirror = dict(primary)
    for key in (
        "full_beats_static13_control",
        "recent_beats_static13_control",
        "validation_beats_static13_control",
    ):
        value = mirror.pop(key)
        mirror[key.replace("static13", "extension")] = value
    return mirror


def _stress_gate_key(gates: dict[str, Any]) -> str:
    known = {
        "downside_capture_max",
        "excess_sharpe_min",
        "formal_evidence_required",
        "full_beats_static13_control",
        "full_beats_extension_control",
        "full_excess_annual_min",
        "max_exposure_pct",
        "no_leverage",
        "primary_core_excess",
        "primary_symmetric_capture_diagnostic",
        "recent_beats_static13_control",
        "recent_beats_extension_control",
        "recent_excess_annual_positive",
        "upside_capture_min_defensive",
        "validation_beats_static13_control",
        "validation_beats_extension_control",
        "validation_excess_noise_floor",
    }
    candidates = [key for key in gates if key not in known]
    if len(candidates) != 1:
        raise RuntimeError(f"cannot resolve stress gate key from {sorted(gates)}")
    return candidates[0]


def _gate_table_specs(
    control_label: str, gates: dict[str, Any]
) -> tuple[dict[str, Any], ...]:
    stress_key = _stress_gate_key(gates)
    return (
        {"check": "downside_capture_max", "prereg_keys": ["downside_capture_max"], "kind": "relative", "metric": "downside_capture", "threshold": 1.0, "operator": "<"},
        {"check": "excess_sharpe_min", "prereg_keys": ["excess_sharpe_min"], "kind": "relative", "metric": "excess_sharpe", "threshold": 0.4, "operator": ">="},
        {"check": "formal_evidence_all_passed", "prereg_keys": ["formal_evidence_required"], "kind": "boolean", "threshold": True, "operator": "=="},
        {"check": f"full_beats_{control_label}_control", "prereg_keys": [f"full_beats_{control_label}_control"], "kind": "comparator", "window": "full", "threshold": 0.0, "operator": "spread>"},
        {"check": "full_excess_annual_min", "prereg_keys": ["full_excess_annual_min"], "kind": "relative", "metric": "excess_hs300_annual", "threshold": 0.08, "operator": ">="},
        {"check": "no_leverage_max_exposure", "prereg_keys": ["max_exposure_pct", "no_leverage"], "kind": "exposure", "threshold": 1.0, "operator": "<="},
        {"check": "primary_core_excess", "prereg_keys": ["primary_core_excess"], "kind": "boolean", "threshold": True, "operator": "=="},
        {"check": "primary_symmetric_capture_diagnostic", "prereg_keys": ["primary_symmetric_capture_diagnostic"], "kind": "boolean", "threshold": True, "operator": "=="},
        {"check": f"recent_beats_{control_label}_control", "prereg_keys": [f"recent_beats_{control_label}_control"], "kind": "comparator", "window": "recent", "threshold": 0.0, "operator": "spread>"},
        {"check": "recent_excess_annual_positive", "prereg_keys": ["recent_excess_annual_positive"], "kind": "relative", "metric": "excess_hs300_recent", "threshold": 0.0, "operator": ">"},
        {"check": stress_key, "prereg_keys": [stress_key], "kind": "stress", "threshold": 0.06, "operator": ">="},
        {"check": "upside_capture_min_defensive", "prereg_keys": ["upside_capture_min_defensive"], "kind": "relative", "metric": "upside_capture", "threshold": 0.0, "operator": ">"},
        {"check": f"validation_beats_{control_label}_control", "prereg_keys": [f"validation_beats_{control_label}_control"], "kind": "comparator", "window": "validation", "threshold": 0.0, "operator": "spread>"},
        {"check": "validation_excess_noise_floor", "prereg_keys": ["validation_excess_noise_floor"], "kind": "relative", "metric": "validation_excess_hs300_annual", "threshold": -0.02, "operator": ">="},
    )


def _candidate_binding() -> dict[str, Any]:
    """绑定 EP（R635/R632B）与 log_amount（R634A）的冻结定义。"""
    c = _constants()
    r635_binding = _r635()._candidate_binding()
    ep = r635_binding["factors"].get(c["ep_factor_id"])
    if ep is None:
        raise RuntimeError("R635 candidate binding missing uf_ep_roe_pb")
    if ep["custom_file_sha256"] != c["ep_custom_file_sha256"]:
        raise RuntimeError("uf_ep_roe_pb custom file changed")
    if ep["definition_fingerprint"] != c["ep_definition_fingerprint"]:
        raise RuntimeError("uf_ep_roe_pb definition fingerprint changed")
    if int(ep["frozen_orientation_sign"]) != 1 or ep["evaluation_direction"] != "high":
        raise RuntimeError("uf_ep_roe_pb orientation changed")
    r634a = json.loads(_paths()["r634a_result"].read_text(encoding="utf-8"))
    if r634a.get("research_id") != "R634A":
        raise RuntimeError("R634A result identity mismatch")
    log_row = r634a.get("metrics", {}).get("factors", {}).get(c["log_amount_factor_id"])
    if log_row is None:
        raise RuntimeError("R634A result missing log_amount")
    if log_row.get("definition_fingerprint") != c["log_amount_definition_fingerprint"]:
        raise RuntimeError("log_amount definition fingerprint changed")
    if int(log_row.get("orientation_sign") or 0) != c["log_amount_orientation_sign"]:
        raise RuntimeError("log_amount orientation_sign changed")
    if log_row.get("orientation_source") != c["log_amount_orientation_source"]:
        raise RuntimeError("log_amount orientation source changed")
    if log_row.get("tier") != "orthogonal_incremental":
        raise RuntimeError("log_amount tier changed")
    log_amount = {
        "factor_id": c["log_amount_factor_id"],
        "label": log_row.get("label"),
        "kind": log_row.get("kind"),
        "declared_direction": log_row.get("declared_direction"),
        "frozen_orientation_sign": int(log_row["orientation_sign"]),
        "frozen_orientation_source": log_row.get("orientation_source"),
        "evaluation_direction": "low",
        "definition_fingerprint": log_row.get("definition_fingerprint"),
        "formula_text": log_row.get("formula_text"),
        "scale_free": log_row.get("scale_free"),
        "warmup_bars": log_row.get("warmup_bars"),
        "dependencies": log_row.get("dependencies"),
        "r634a_train_ic": log_row.get("incremental_ic", {}).get("windows", {}).get("train", {}).get("directional_mean"),
        "r634a_validation_ic": log_row.get("incremental_ic", {}).get("windows", {}).get("validation", {}).get("directional_mean"),
        "r634a_q_value": log_row.get("q_value"),
        "r634a_max_core_abs_corr": log_row.get("core_correlation", {}).get("max_abs_mean_signed"),
        "r634a_tier": log_row.get("tier"),
    }
    return {
        "r632b_factor_definition_bundle_sha256": r635_binding["factor_definition_bundle_sha256"],
        "factors": {
            "uf_ep_roe_pb": ep,
            "log_amount": log_amount,
        },
    }


def _score_binding_for_prepared(prepared: Any, fields: tuple[str, ...]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for field in fields:
        if field not in prepared.market_data.fields:
            raise RuntimeError(f"prepared matrix missing score field: {field}")
        out[field] = _r630().array_digest(prepared.market_data.fields[field])
    return out


def _conditional_panel(
    panel: pl.DataFrame,
    candidate_panel: pl.DataFrame,
    universe: dict[str, Any],
) -> tuple[pl.DataFrame, dict[str, Any]]:
    """构造 13 核心 rank 与 3 个 conditional 扩展 score。

    R578 的真实 conditional 语义（不是对 core_score 做标量乘数）：
    每个核心因子按确认 pair 的宏观状态多数投票得到 support；
    support>=0.5 的核心因子进入等权 composite；活跃核心因子数 <2 时
    fallback 为全部 13 核心因子权重 1。新因子没有 pair，不参与投票，
    作为常开成员以权重 1 进入 composite；fallback 时即为含新因子的
    extended core_score。
    """
    c = _constants()
    r578 = _r578()
    rank_frame, core_diag = _r635()._core_rank_frame(panel, candidate_panel)
    expected = panel.select("symbol", "date").sort(["date", "symbol"])
    if not rank_frame.select("symbol", "date").sort(["date", "symbol"]).equals(expected):
        raise RuntimeError("core rank frame symbol/date axis mismatch")

    # EP：与 R635 完全相同的 R632B work panel 物化路径。
    r632 = _r632b()
    r632._ensure_runtime_registry()
    work, work_evidence = r632.build_work_panel(
        list(universe["selected_symbols"]), cutoff=c["end"]
    )
    work_keys = work.select("symbol", "date").unique()
    if work_keys.height != work.height:
        raise RuntimeError("R632B work panel has duplicate symbol/date rows")
    if c["ep_factor_id"] not in work.columns:
        raise RuntimeError("R632B work panel missing uf_ep_roe_pb")
    rank_frame = rank_frame.join(
        work.select(["symbol", "date", c["ep_factor_id"]]),
        on=["symbol", "date"],
        how="left",
    )
    if rank_frame.height != panel.height:
        raise RuntimeError("EP join changed panel row count")
    rank_frame = rank_frame.with_columns(
        _r635()
        ._directional_percentile_expr(c["ep_factor_id"], "high")
        .cast(pl.Float64)
        .alias("_r636_rank_ep")
    )

    # log_amount：R634A 的物化方式（app.strategy.scoring.materialize_scoring_columns）。
    log_frame = materialize_scoring_columns(
        candidate_panel.select(["symbol", "date", "amount"]),
        [c["log_amount_factor_id"]],
    ).sort(["symbol", "date"])
    rank_frame = rank_frame.join(
        log_frame.select(["symbol", "date", c["log_amount_factor_id"]]),
        on=["symbol", "date"],
        how="left",
    )
    if rank_frame.height != panel.height:
        raise RuntimeError("log_amount join changed panel row count")
    rank_frame = rank_frame.with_columns(
        _r635()
        ._directional_percentile_expr(c["log_amount_factor_id"], "low")
        .cast(pl.Float64)
        .alias("_r636_rank_log_amount")
    )

    # R578 宏观状态与逐因子 support：原样复用 state_frame 与 pair 表。
    pairs = r578.load_confirmed_pairs(ROOT)
    if len(pairs) != 73:
        raise RuntimeError(f"confirmed pair count changed: {len(pairs)} != 73")
    macro_frame = r578._load_macro_frame(ROOT)
    state_frames = []
    for macro_id in sorted({str(row["macro_id"]) for row in pairs}):
        state = _r576().state_frame(
            macro_frame,
            macro_id,
            start=c["start"],
            train_end=c["train_end"],
        )
        state_frames.append(state.select("date", pl.col("_high").alias(f"_state_{macro_id}")))
    states = state_frames[0]
    for extra in state_frames[1:]:
        states = states.join(extra, on="date", how="left")
    rank_frame = rank_frame.join(states, on="date", how="left").sort(["date", "symbol"])

    factor_ids = sorted(r578.FACTOR_DIRECTIONS)
    pair_by_factor: dict[str, list[dict[str, Any]]] = {factor_id: [] for factor_id in factor_ids}
    for pair in pairs:
        pair_by_factor[str(pair["factor_id"])].append(pair)
    for factor_id in factor_ids:
        factor_pairs = pair_by_factor[factor_id]
        if not factor_pairs:
            raise RuntimeError(f"core factor has no confirmed pairs: {factor_id}")
        votes = []
        for pair in factor_pairs:
            state = pl.col(f"_state_{pair['macro_id']}")
            active = (
                state == 1
                if pair["direction"] == "high_state_better"
                else state == 0
            )
            votes.append(
                pl.when(active)
                .then(1.0)
                .otherwise(pl.when(state.is_null()).then(None).otherwise(0.0))
            )
        support = pl.sum_horizontal([vote.fill_null(0.0) for vote in votes]) / float(
            len(factor_pairs)
        )
        rank_frame = rank_frame.with_columns(
            support.alias(f"_support_{factor_id}"),
            (support >= c["support_threshold"]).cast(pl.Int8).alias(f"_active_{factor_id}"),
        )

    rank_frame = rank_frame.with_columns(
        pl.sum_horizontal([pl.col(f"_active_{factor_id}") for factor_id in factor_ids]).alias(
            "_n_active"
        )
    )
    fallback = pl.col("_n_active") < c["min_active_factors"]
    for factor_id in factor_ids:
        rank_frame = rank_frame.with_columns(
            pl.when(fallback)
            .then(1)
            .otherwise(pl.col(f"_active_{factor_id}"))
            .alias(f"_weight_{factor_id}")
        )

    core_cols = [f"_r635_core_rank_{factor_id}" for factor_id in factor_ids]
    numerator = pl.sum_horizontal(
        [
            pl.when(
                (pl.col(f"_weight_{factor_id}") == 1)
                & pl.col(column).is_not_null()
            )
            .then(pl.col(column))
            .otherwise(0.0)
            for factor_id, column in zip(factor_ids, core_cols, strict=True)
        ]
    )
    denominator = pl.sum_horizontal(
        [
            pl.when(
                (pl.col(f"_weight_{factor_id}") == 1)
                & pl.col(column).is_not_null()
            )
            .then(1.0)
            .otherwise(0.0)
            for factor_id, column in zip(factor_ids, core_cols, strict=True)
        ]
    )
    rank_frame = rank_frame.with_columns(
        (numerator / denominator * 100.0).alias("_r636_r578_score_recomputed")
    )

    comparison = (
        rank_frame.select("symbol", "date", "_r636_r578_score_recomputed")
        .join(
            panel.select("symbol", "date", "score"),
            on=["symbol", "date"],
            how="full",
            coalesce=True,
        )
    )
    score_null_mismatch = comparison.filter(
        pl.col("_r636_r578_score_recomputed").is_null() != pl.col("score").is_null()
    ).height
    score_max_abs_diff = float(
        comparison.select(
            (pl.col("_r636_r578_score_recomputed") - pl.col("score")).abs().max()
        ).item()
        or 0.0
    )
    if score_null_mismatch or score_max_abs_diff > 1e-9:
        raise RuntimeError(
            "R578 conditional score reconstruction mismatch: "
            f"null={score_null_mismatch}, max_abs={score_max_abs_diff}"
        )

    variant_extras = {
        "conditional_ep": ["_r636_rank_ep"],
        "conditional_log_amount": ["_r636_rank_log_amount"],
        "conditional_ep_log_amount": ["_r636_rank_ep", "_r636_rank_log_amount"],
    }
    fields = c["score_fields"]
    for variant, extras in variant_extras.items():
        num_variant = numerator
        den_variant = denominator
        for column in extras:
            num_variant = num_variant + pl.when(pl.col(column).is_not_null()).then(
                pl.col(column)
            ).otherwise(0.0)
            den_variant = den_variant + pl.when(pl.col(column).is_not_null()).then(
                1.0
            ).otherwise(0.0)
        rank_frame = rank_frame.with_columns(
            (num_variant / den_variant * 100.0).alias(fields[variant]),
            (
                pl.mean_horizontal([pl.col(name) for name in [*core_cols, *extras]])
                * 100.0
            ).alias(f"_r636_extended_core_{variant}"),
        )

    out = rank_frame.select(
        "symbol",
        "date",
        "_n_active",
        fallback.alias("_fallback"),
        *[fields[variant] for variant in c["conditional_variants"]],
        *[f"_r636_extended_core_{variant}" for variant in c["conditional_variants"]],
    ).join(
        panel.select("symbol", "date", "score", "core_score", "active_factor_count"),
        on=["symbol", "date"],
        how="left",
    )
    if out.height != panel.height:
        raise RuntimeError("conditional panel row count mismatch")

    def coverage(field: str) -> dict[str, Any]:
        full = out.filter(
            (pl.col("date") >= c["start"]) & (pl.col("date") <= c["end"])
        )
        return {
            "full_rows": int(full.height),
            "non_null_rows": int(full[field].is_not_null().sum()),
            "non_null_ratio": round(
                int(full[field].is_not_null().sum()) / full.height, 10
            )
            if full.height
            else None,
            "min": float(full[field].min()) if full[field].null_count() < full.height else None,
            "max": float(full[field].max()) if full[field].null_count() < full.height else None,
        }

    fallback_by_window: dict[str, Any] = {}
    for window, (start, end) in c["windows"].items():
        rows = out.filter((pl.col("date") >= start) & (pl.col("date") <= end))
        count = int(rows["_fallback"].sum())
        fallback_by_window[window] = {
            "rows": int(rows.height),
            "fallback_rows": count,
            "fallback_share": round(count / rows.height, 10) if rows.height else None,
            "min_active_factor": int(rows["_n_active"].min()) if rows.height else None,
            "max_active_factor": int(rows["_n_active"].max()) if rows.height else None,
        }

    fallback_equivalence: dict[str, Any] = {}
    for variant in c["conditional_variants"]:
        rows = out.filter(pl.col("_fallback"))
        diff = float(
            rows.select(
                (pl.col(fields[variant]) - pl.col(f"_r636_extended_core_{variant}")).abs().max()
            ).item()
            or 0.0
        )
        fallback_equivalence[variant] = {
            "fallback_rows": int(rows.height),
            "max_abs_difference_vs_extended_core": diff,
        }

    active_distribution = (
        out.group_by("_n_active").len().sort("_n_active").to_dicts()
    )
    extra_coverage = {
        "ep": {
            "full_rows": int(out.height),
            "non_null_rows": int(rank_frame["_r636_rank_ep"].is_not_null().sum()),
        },
        "log_amount": {
            "full_rows": int(out.height),
            "non_null_rows": int(rank_frame["_r636_rank_log_amount"].is_not_null().sum()),
        },
    }
    work_evidence = {
        key: value for key, value in work_evidence.items() if key != "build_seconds"
    }
    diagnostics = {
        "core_reconstruction": core_diag,
        "r578_score_reconstruction": {
            "rows": int(comparison.height),
            "null_mismatch_rows": score_null_mismatch,
            "max_abs_difference_vs_r630_score": score_max_abs_diff,
            "exact_float_equal": score_max_abs_diff == 0.0,
        },
        "active_factor_distribution": active_distribution,
        "fallback_by_window": fallback_by_window,
        "fallback_equivalence": fallback_equivalence,
        "conditional_score_coverage": {
            variant: coverage(fields[variant]) for variant in c["conditional_variants"]
        },
        "extra_factor_rank_coverage": extra_coverage,
        "r632b_work_panel_evidence": work_evidence,
        "gate_semantics": {
            "pair_table": "R577A/R578 73 confirmed pairs frozen; not retrained",
            "support": "sum(binary pair votes with null macro state=0) / n_pairs_of_factor",
            "support_threshold": c["support_threshold"],
            "min_active_factors": c["min_active_factors"],
            "fallback": "all 13 core factors weight 1, equivalent to 13-factor core_score",
            "new_factors": "no pair; do not vote; always included with weight 1 when rank non-null",
            "active_conditional": "equal-weight mean over active core factor ranks plus all new factor ranks with non-null values",
        },
    }
    return out, diagnostics


def _prepared_preview(prepared: Any) -> dict[str, Any]:
    return _r630()._prepared_preview(prepared)


def _load_fixed_panel_and_prepared(root: Path = ROOT) -> dict[str, Any]:
    base = _r630()._load_fixed_panel_and_prepared(Path(root))
    universe = base["universe"]
    panel, diagnostics = _conditional_panel(
        base["panel"], base["candidate_panel"], universe
    )
    p5 = base["p5"]
    prepared_by_window: dict[str, Any] = {}
    prepared_matrix: dict[str, Any] = {}
    score_binding: dict[str, Any] = {}
    for window, _ in _constants()["windows"].items():
        prepared = p5._extend_prepared_with_panel(
            base["prepared_by_window"][window],
            panel,
            list(_constants()["extra_score_fields"]),
        )
        preview = _prepared_preview(prepared)
        if preview["symbols"] != _constants()["expected_fixed_symbols"]:
            raise RuntimeError(f"R636 prepared {window} symbol count changed")
        if preview["dates"] != _constants()["expected_prepared_dates"][window]:
            raise RuntimeError(
                f"R636 prepared {window} dates {preview['dates']} != "
                f"{_constants()['expected_prepared_dates'][window]}"
            )
        prepared_by_window[window] = prepared
        prepared_matrix[window] = preview
        score_binding[window] = _score_binding_for_prepared(
            prepared, _constants()["extra_score_fields"]
        )
    return {
        **base,
        "panel": panel,
        "prepared_by_window": prepared_by_window,
        "prepared_matrix": prepared_matrix,
        "score_binding": score_binding,
        "score_diagnostics": diagnostics,
    }


def _source_binding() -> dict[str, Any]:
    p = _paths()
    items = {
        "r630": (p["r630_prereg"], p["r630_result"], p["r630_markdown"], p["r630_runner"]),
        "r634a": (p["r634a_prereg"], p["r634a_result"], p["r634a_markdown"], p["r634a_runner"]),
        "r635": (p["r635_prereg"], p["r635_result"], p["r635_markdown"], p["r635_runner"]),
        "r632b": (p["r632b_prereg"], p["r632b_result"], p["r632b_markdown"], p["r632b_runner"]),
    }
    out: dict[str, Any] = {}
    for name, (prereg, result, markdown, runner) in items.items():
        out[name] = {
            "preregistration_sha256": verify_sidecar(prereg),
            "result_sha256": verify_sidecar(result),
            "markdown_sha256": verify_sidecar(markdown),
            "runner_sha256": sha256(runner),
        }
    return out


def _snapshot_binding(root: Path, universe: dict[str, Any], prepared_matrix: dict[str, Any]) -> dict[str, Any]:
    return _r630()._snapshot_binding(Path(root), universe, prepared_matrix)


def _runtime_binding() -> dict[str, Any]:
    binding = _r630()._runtime_binding()
    required = [
        "backtest/engine.py",
        "backtest/strategy.py",
        "backtest/matrix.py",
        "strategy/engine.py",
        "strategy/scoring.py",
    ]
    files = dict(binding.get("files") or {})
    missing = [name for name in required if not files.get(name)]
    if missing:
        raise RuntimeError(f"runtime binding missing required files: {missing}")
    return binding


def _input_hashes(
    snapshot: dict[str, Any],
    runtime_binding: dict[str, Any],
    prepared_matrix: dict[str, Any],
    source_binding: dict[str, Any],
    universe: dict[str, Any],
    candidate_binding: dict[str, Any],
) -> dict[str, str]:
    out: dict[str, str] = {
        "kline_daily_enriched_full": snapshot["kline_daily_enriched_full"]["sha256"],
        "kline_daily_enriched_through_2026_11_05": snapshot[
            "kline_daily_enriched_through_2026_11_05"
        ]["sha256"],
        "v3_timeseries": snapshot["v3_timeseries"]["sha256"],
        "membership": snapshot["membership_sha256"],
        "industry": snapshot["industry_sha256"],
        "confirmed_pairs": snapshot["confirmed_pairs_sha256"],
        "runtime_code_sha256": str(runtime_binding["code_sha256"]),
        "current_members": universe["current_members"]["sha256"],
        "fixed_pool_symbols": universe["selected_symbols_sha256"],
        "fixed_pool_coverage_table": universe["coverage_table_sha256"],
        "fixed_pool_exclusion_table": universe["exclusion_table_sha256"],
        "r632b_factor_definitions": candidate_binding["r632b_factor_definition_bundle_sha256"],
    }
    for window, item in snapshot["kline_daily_enriched_windows"].items():
        out[f"kline_daily_enriched_window_{window}"] = item["sha256"]
    for window, item in prepared_matrix.items():
        out[f"prepared_matrix_{window}_symbols"] = item["symbols_sha256"]
        out[f"prepared_matrix_{window}_dates"] = item["dates_sha256"]
        out[f"prepared_matrix_{window}_close"] = item["close_sha256"]
    for file_name, value in runtime_binding["files"].items():
        safe = file_name.replace("/", "_").replace(".", "_")
        out[f"runtime_{safe}"] = value
    for source, item in source_binding.items():
        for key, value in item.items():
            out[f"{source}_{key}"] = value
    for factor_id, item in candidate_binding["factors"].items():
        out[f"candidate_{factor_id}_definition_fingerprint"] = item["definition_fingerprint"]
        if item.get("custom_file_sha256"):
            out[f"candidate_{factor_id}_definition_file_sha256"] = item["custom_file_sha256"]
    return out


def _run_matrix_document() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for variant in _constants()["variants"]:
        for window, costs in _constants()["costs"].items():
            for cost in costs:
                rows.append({"variant": variant, "window": window, "cost": cost})
    if len(rows) != 36:
        raise RuntimeError("R636 run matrix count mismatch")
    return rows


def scientific_design() -> dict[str, Any]:
    c = _constants()
    return {
        "research_id": "R636",
        "research_type": RESEARCH_TYPE,
        "question": (
            "在 R630 固定 283 只当前成分池上，把 R635 的 uf_ep_roe_pb 与 R634A 的 "
            "log_amount 分别/同时加入 R578 的 73-pair 宏观门控底层评分，两个防御机制"
            "能否叠加，使 validation 逼近 -2% 噪声底线且 full/recent 不输 static13？"
        ),
        "hypothesis": (
            "若宏观门控的坏时期收缩与 EP/log_amount 的增量信息互补，conditional 扩展"
            "variant 应在 validation 2x 上优于 R630 static13 control（-14.35%）并接近"
            "-2%，同时 full/recent 至少不输 static13；若不能，则保留为负知识。"
            "log_amount 的 R634A validation 增量 IC 近零（+0.000161）且 scale_free=false，"
            "本变体只作为预注册组合检验，不假定其有效。"
        ),
        "universe_policy": "fixed_current_constituents",
        "historical_pit_claim": False,
        "survivorship_bias": "acknowledged",
        "windows": {
            name: {"start": str(start), "end": str(end)}
            for name, (start, end) in c["windows"].items()
        },
        "coverage_window": {
            "start": str(c["coverage_start"]),
            "end": str(c["coverage_end"]),
        },
        "costs": {name: list(values) for name, values in c["costs"].items()},
        "variants": {
            "static13_control": "R630 static_equal 原样：13 因子 rank percentile 等权 core_score",
            "conditional_ep": "R578 73-pair 宏观门控作用于 13 核心因子；uf_ep_roe_pb（sign=+1）作为无 pair 常开成员进入底层等权 composite",
            "conditional_log_amount": "R578 73-pair 宏观门控作用于 13 核心因子；log_amount（R634A sign=-1）作为无 pair 常开成员进入底层等权 composite",
            "conditional_ep_log_amount": "同一宏观门控作用于 13 核心因子；uf_ep_roe_pb 与 log_amount 作为无 pair 常开成员，15 因子等权 composite",
        },
        "primary_variant": "conditional_ep / conditional_log_amount / conditional_ep_log_amount（逐个）",
        "control_variant": "static13_control",
        "mirror_primary_variant": "static13_control",
        "mirror_control_variant": "conditional_ep / conditional_log_amount / conditional_ep_log_amount（逐个）",
        "run_matrix": _run_matrix_document(),
        "expected_run_count": 36,
        "execution": {
            "matching": "open_t+1",
            "max_positions": 10,
            "max_hold_days": 60,
            "industry_cap": 3,
            "stop_loss": -0.12,
            "trailing_stop": None,
            "position_sizing": "equal",
            "entry_score": 70,
            "exit_score": 40,
            "top_rank": 20,
            "cost_multiplier": 2,
            "cost_stress_multiplier": 3,
            "cost_warning_multiplier": 5,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "standard_validation": {
            "schema_version": 1,
            "suite_version": "v1",
            "gbm": {
                "status": "not_applicable",
                "required": False,
                "reason": "R636 是纯历史固定当前成分池 diagnostic_simulation，不产生新策略声明或 GBM 压力结论。",
            },
            "parameter_mc": {
                "status": "not_applicable",
                "required": False,
                "reason": "无参数搜索；R578 的 73 pair、13 核心方向/权重、宏观阈值、EP/log_amount 方向与 14 条 gate 全部冻结。",
            },
            "artifacts": [],
        },
    }


def _known_limits() -> list[str]:
    return [
        "R636 是 diagnostic_simulation：universe_policy=fixed_current_constituents、historical_pit_claim=false；用 2026-12-07 当前 300 成分回溯 2022-2026 历史，存在明确选池前视偏差，结论不可声称历史 PIT alpha，不可升级 active。",
        "固定池直接复用 R630：当前 300 成分中按 2022-01-05..2024-12-31（725 sessions）kline 覆盖率 >=95% 选出的 283 只；symbol hash 必须等于 R630 已发布值。",
        "R578 的真实 conditional 语义是逐核心因子的二元选择门控，不是对 core_score 的标量乘数：support = sum(pair votes with null state=0)/该因子 pair 数，support>=0.5 的核心因子进入等权 composite；活跃核心因子 <2 时 fallback 为全部 13 核心权重 1。",
        "新因子没有 R577A/R578 confirmed pair，不参与门控投票，只能以权重 1 常开进入底层等权 composite；因此 conditional_ep / conditional_log_amount / conditional_ep_log_amount 的 active 期 = 活跃核心因子 rank 与新因子 rank 的等权均值，fallback 期 = 含新因子的 extended core_score。不得把本注入方式解释为对新因子本身做了宏观择时。",
        "EP 因子来自 R632B/R635：uf_ep_roe_pb custom file sha256=bc2b5cea..., definition fingerprint=sha256:93f5f75c..., direction=high/sign=+1；不重新定向或调参。",
        "log_amount 来自 R634A：definition fingerprint=sha256:563f66b7..., orientation_sign=-1（train_sign，direction=low）；R634A 明确提示 validation 增量 IC 近零（+0.000161）且 scale_free=false，组合层不得假定其有效；R636 照跑并如实报告负知识。",
        "所有 run 都经 R578._run_window -> StrategyBacktestService.run_with_evidence + require_formal_evidence；但研究类型仍是 diagnostic_simulation，formal_evidence 不作为 project_formal 准入声明。",
        "Kline 数据截止 2026-11-05；所有窗口、收益和指标只使用 <=2026-11-05。行业历史来自 r526 重建 proxy，不是严格发布时点 vintage；行业上限结果对分类修订敏感。",
        "3x full >=6% 是压力门禁；5x 只作成本压力披露，不作为硬否决条件。无杠杆、max_exposure<=100%。",
        "R630 static13 control 必须与 R630 已发布 static_equal 的 9 个 run 逐位一致；任何不一致即 fail-closed，不发布扩展结论。",
        "结果只表示固定当前成分池上的历史诊断和负知识；没有前向 OOS、订单、纸面目标或生产启用。",
    ]


def freeze_preregistration(root: Path = ROOT) -> Path:
    root = Path(root)
    paths = _paths()
    if paths["prereg"].exists() or paths["prereg"].with_name(paths["prereg"].name + ".sha256").exists():
        raise FileExistsError(f"R636 preregistration already exists: {paths['prereg']}")
    loaded = _load_fixed_panel_and_prepared(root)
    universe = loaded["universe"]
    prepared_matrix = loaded["prepared_matrix"]
    snapshot = _snapshot_binding(root, universe, prepared_matrix)
    runtime_binding = _runtime_binding()
    source_binding = _source_binding()
    candidate_binding = _candidate_binding()
    design = scientific_design()
    gates = _gate_definitions()
    mirror_gates = _mirror_gate_definitions()
    input_hashes = _input_hashes(
        snapshot, runtime_binding, prepared_matrix, source_binding, universe, candidate_binding
    )
    payload = {
        "schema_version": 1,
        "research_id": "R636",
        "research_type": RESEARCH_TYPE,
        "question": design["question"],
        "hypothesis": design["hypothesis"],
        "study_scope": "research_only",
        "runner": "scripts/research_r636_conditional_extension_interaction.py",
        "runner_sha256": sha256(Path(__file__).resolve()),
        "data_source": "project_historical_fixed_current_constituents",
        "input_hashes": input_hashes,
        "parameters": {
            **design,
            "universe_policy": "fixed_current_constituents",
            "historical_pit_claim": False,
            "survivorship_bias": "acknowledged",
            "portfolio_binding_required": True,
            "universe": universe,
            "gate_definitions": gates,
            "mirror_gate_definitions": mirror_gates,
            "gate_table_row_count": 14,
            "prereg_gate_key_count": len(gates),
            "known_limits": _known_limits(),
            "snapshot_binding": snapshot,
            "prepared_matrix_binding": {
                "measured_before_any_return_run": True,
                "windows": prepared_matrix,
                "score_binding": loaded["score_binding"],
            },
            "runtime_code_binding": {
                "measured_before_any_return_run": True,
                **runtime_binding,
            },
            "source_artifact_binding": source_binding,
            "candidate_factor_binding": candidate_binding,
            "conditional_injection_semantics": loaded["score_diagnostics"]["gate_semantics"],
            "score_semantics": {
                "core_rank_percentile": "(rank_average - 1) / max(n_non_null - 1, 1), clipped [0,1], direction-adjusted",
                "new_factor_rank_percentile": "same formula and MIN_CROSS_SECTION=30 as R578 core factors",
                "null_semantics": "conditional vote null macro state = 0; rank nulls skipped in weighted mean; all-null row stays null",
                "new_factors": "always-on weight 1 when rank non-null; never participate in pair votes",
                "fallback": "if active core factor count < 2, all 13 core weights become 1; with new factors this equals extended core_score",
            },
            "gate_evaluation_policy": {
                "copy_original_r578_thresholds_verbatim": True,
                "threshold_changes": [],
                "primary": "each conditional variant vs static13_control",
                "control": "static13_control",
                "mirror_primary": "static13_control",
                "mirror_control": "each conditional variant",
                "beats_checks": "primary minus control > 0",
                "fail_closed": True,
                "all_pass_conclusion": "diagnostic_only",
                "any_fail_conclusion": "rejected",
                "gate_table_row_count": 14,
                "prereg_gate_key_count": len(gates),
                "gate_table_row_count_note": (
                    "max_exposure_pct 与 no_leverage 合并为一条 no_leverage_max_exposure 检查，"
                    "因此 15 个 gate 字段由 14 条 admission check 承载。"
                ),
            },
            "static_control_consistency_binding": {
                "r630_result_sha256": source_binding["r630"]["result_sha256"],
                "r630_preregistration_sha256": source_binding["r630"]["preregistration_sha256"],
                "required_run_count": 9,
                "required_fields": ["stats", "trade_count", "metrics", "control_relative_metrics"],
            },
            "score_diagnostics": loaded["score_diagnostics"],
        },
        "sample": {
            "coverage": {
                "start": str(_constants()["coverage_start"]),
                "end": str(_constants()["coverage_end"]),
                "sessions": 725,
            },
            **{
                window: {
                    "start": str(_constants()["windows"][window][0]),
                    "end": str(_constants()["windows"][window][1]),
                    "load_start": prepared_matrix[window]["start"],
                    "load_end": prepared_matrix[window]["end"],
                }
                for window in ("full", "train", "validation", "recent")
            },
            "pit_end": "2026-11-05",
        },
        "execution": {
            key: design["execution"][key]
            for key in (
                "matching",
                "cost_multiplier",
                "cost_stress_multiplier",
                "cost_warning_multiplier",
                "leverage",
                "max_exposure_pct",
            )
        },
        "gates": {
            **gates,
            **mirror_gates,
            "known_limits": _known_limits(),
            "gate_table_row_count": 14,
            "prereg_gate_key_count": len(gates),
        },
        "falsification_checks": [
            "universe_policy=fixed_current_constituents and historical_pit_claim=false are fixed before any return run",
            "fixed pool = R630 current_members.json 300 ∩ train 2022-01-05..2024-12-31 coverage >=95% (725 sessions)",
            "fixed pool selected symbols, coverage table, exclusion list and all three SHA-256 are frozen",
            "R630 full/window kline trees, v3 tree, industry hash, membership hash and 73 pair hash are bound",
            "prepared matrix symbols/dates/rows/close_sha256 and three conditional score arrays are measured before any return run",
            "runtime per-file code_sha256 and full code bundle are bound before any return run",
            "R634A log_amount definition fingerprint and R635/B632B EP definition are bound; no reorientation or pair retraining",
            "R578 73-pair support threshold 0.5, MIN_ACTIVE_FACTORS=2 fallback and null-as-zero semantics are reconstructed and matched against R630 score exactly",
            "four variants x four windows x 2x/3x plus full 5x = 36 runs",
            "R578/R630 14 admission checks / 15 gate keys are copied verbatim; no threshold relaxation",
            "static13_control must reproduce R630 static_equal 9-run published numbers bit-for-bit before conditional gates",
            "pure historical data only, cutoff 2026-11-05; no forward collection, sync, scheduler or network",
            "output_policy all false/null; no orders, paper target or active version",
        ],
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    ResearchPreregistration.model_validate(payload)
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    _write_immutable(paths["prereg"], raw)
    return paths["prereg"]


def _verify_binding(root: Path = ROOT, *, with_prepared: bool = False) -> dict[str, Any]:
    paths = _paths()
    prereg = ResearchPreregistration.model_validate_json(paths["prereg"].read_bytes())
    prereg_hash = verify_sidecar(paths["prereg"])
    if prereg.research_id != "R636" or prereg.research_type != RESEARCH_TYPE:
        raise RuntimeError("R636 preregistration identity mismatch")
    if prereg.runner_sha256 != sha256(Path(__file__).resolve()):
        raise RuntimeError("R636 runner hash no longer matches preregistration")
    if prereg.parameters.get("gate_definitions") != _gate_definitions():
        raise RuntimeError("R636 prereg gate definitions changed")
    if prereg.parameters.get("mirror_gate_definitions") != _mirror_gate_definitions():
        raise RuntimeError("R636 prereg mirror gate definitions changed")
    if prereg.parameters.get("universe_policy") != "fixed_current_constituents":
        raise RuntimeError("R636 universe policy changed")
    if prereg.parameters.get("historical_pit_claim") is not False:
        raise RuntimeError("R636 historical PIT claim must be false")
    universe = _r630().build_fixed_universe(root)
    frozen_universe = prereg.parameters["universe"]
    for key in (
        "selected_symbols",
        "selected_symbols_sha256",
        "coverage_table_sha256",
        "exclusion_table_sha256",
    ):
        if universe[key] != frozen_universe[key]:
            raise RuntimeError(f"R636 fixed universe changed: {key}")
    if universe["current_members"]["sha256"] != frozen_universe["current_members"]["sha256"]:
        raise RuntimeError("R636 current_members.json changed")
    snapshot = prereg.parameters["snapshot_binding"]
    actual_snapshot = {
        "kline_daily_enriched_full": _r630().tree_hash(paths["kline"]),
        "kline_daily_enriched_through_2026_11_05": _r630().tree_hash(
            paths["kline"], None, _constants()["end"]
        ),
        "v3_timeseries": _r630().tree_hash(paths["v3"]),
        "membership_sha256": sha256(paths["membership"]),
        "industry_sha256": sha256(paths["industry"]),
        "confirmed_pairs_sha256": _r578().confirmed_pair_hash(
            _r578().load_confirmed_pairs(root)
        ),
    }
    for key, value in actual_snapshot.items():
        if value != snapshot[key]:
            raise RuntimeError(f"R636 input changed: {key}")
    for window, item in snapshot["kline_daily_enriched_windows"].items():
        current = _r630().tree_hash(
            paths["kline"],
            date.fromisoformat(item["load_start"]),
            date.fromisoformat(item["load_end"]),
        )
        if current["sha256"] != item["sha256"]:
            raise RuntimeError(f"R636 window kline tree changed: {window}")
    runtime_binding = _runtime_binding()
    frozen_runtime = prereg.parameters["runtime_code_binding"]
    if runtime_binding["code_sha256"] != frozen_runtime["code_sha256"]:
        raise RuntimeError("R636 runtime code bundle changed")
    for file_name, value in runtime_binding["files"].items():
        if frozen_runtime["files"].get(file_name) != value:
            raise RuntimeError(f"R636 runtime code file changed: {file_name}")
    source_binding = _source_binding()
    if source_binding != prereg.parameters["source_artifact_binding"]:
        raise RuntimeError("R636 published source artifact bytes changed")
    candidate_binding = _candidate_binding()
    if candidate_binding != prereg.parameters["candidate_factor_binding"]:
        raise RuntimeError("R636 candidate factor definition binding changed")
    result: dict[str, Any] = {
        "preregistration_sha256": prereg_hash,
        "universe": universe,
        "snapshot_binding": snapshot,
        "runtime_code_binding": frozen_runtime,
        "source_artifact_binding": source_binding,
        "candidate_factor_binding": candidate_binding,
    }
    if with_prepared:
        loaded = _load_fixed_panel_and_prepared(root)
        if loaded["prepared_matrix"] != prereg.parameters["prepared_matrix_binding"]["windows"]:
            raise RuntimeError("R636 prepared matrix binding mismatch")
        if loaded["score_binding"] != prereg.parameters["prepared_matrix_binding"]["score_binding"]:
            raise RuntimeError("R636 conditional score binding mismatch")
        if loaded["score_diagnostics"] != prereg.parameters["score_diagnostics"]:
            raise RuntimeError("R636 score diagnostics changed")
        if loaded["universe"]["selected_symbols_sha256"] != universe["selected_symbols_sha256"]:
            raise RuntimeError("R636 fixed universe mismatch between builds")
        result.update(loaded)
    return result


def preflight(root: Path = ROOT) -> dict[str, Any]:
    binding = _verify_binding(root, with_prepared=True)
    return {
        "research_id": "R636",
        "research_type": RESEARCH_TYPE,
        "preregistration_sha256": binding["preregistration_sha256"],
        "runner_sha256": sha256(Path(__file__).resolve()),
        "design": scientific_design(),
        "gate_definitions": _gate_definitions(),
        "mirror_gate_definitions": _mirror_gate_definitions(),
        "gate_table_row_count": 14,
        "prereg_gate_key_count": len(_gate_definitions()),
        "universe_summary": binding["universe"]["summary"],
        "selected_symbols_sha256": binding["universe"]["selected_symbols_sha256"],
        "prepared_matrix_binding": binding["prepared_matrix"],
        "score_binding": binding["score_binding"],
        "score_diagnostics": binding["score_diagnostics"],
        "runtime_code_binding": binding["runtime_code_binding"],
        "snapshot_binding": binding["snapshot_binding"],
        "expected_run_count": 36,
        "run_matrix": _run_matrix_document(),
    }


def design_check(root: Path = ROOT) -> dict[str, Any]:
    loaded = _load_fixed_panel_and_prepared(root)
    return {
        "research_id": "R636",
        "research_type": RESEARCH_TYPE,
        "universe_summary": loaded["universe"]["summary"],
        "selected_symbols_sha256": loaded["universe"]["selected_symbols_sha256"],
        "prepared_matrix_binding": loaded["prepared_matrix"],
        "score_binding": loaded["score_binding"],
        "score_diagnostics": loaded["score_diagnostics"],
        "runtime_code_sha256": _runtime_binding()["code_sha256"],
        "source_artifact_binding": _source_binding(),
        "candidate_factor_binding": _candidate_binding(),
        "expected_run_count": 36,
        "run_matrix": _run_matrix_document(),
    }


def _evaluate_gate(
    runs: dict[str, dict[str, Any]],
    primary_variant: str,
    control_variant: str,
    primary_relative: dict[str, Any],
    control_relative: dict[str, Any],
    hs300: dict[str, float],
    equal_weight: dict[str, float],
    gates: dict[str, Any],
    control_label: str,
) -> dict[str, Any]:
    defensive = evaluate_gate_policy_excess(
        {"id": primary_variant, "relative_metrics": primary_relative},
        capture_profile="defensive",
    )
    symmetric = evaluate_gate_policy_excess(
        {"id": primary_variant, "relative_metrics": primary_relative},
        capture_profile="symmetric",
    )
    stress_3x = _r554()._period_comparison(
        runs[f"{primary_variant}|full|3x"], hs300, equal_weight
    )
    stress_excess = _r630()._annualize(
        float(stress_3x["excess_hs300"]), int(stress_3x["returns_observations"])
    )
    formal = [
        runs[f"{primary_variant}|full|2x"]["formal_evidence"],
        runs[f"{primary_variant}|full|3x"]["formal_evidence"],
        runs[f"{primary_variant}|recent|2x"]["formal_evidence"],
        runs[f"{primary_variant}|validation|2x"]["formal_evidence"],
    ]
    max_avg_exposure = max(
        float(runs[f"{variant}|full|{cost}"]["stats"].get("avg_exposure") or 0.0)
        for variant in _constants()["variants"]
        for cost in _constants()["costs"]["full"]
    )
    stress_key = _stress_gate_key(gates)
    checks = {
        "downside_capture_max": (
            _number(primary_relative.get("downside_capture")) is not None
            and float(primary_relative["downside_capture"]) < 1.0
        ),
        "excess_sharpe_min": (
            _number(primary_relative.get("excess_sharpe")) is not None
            and float(primary_relative["excess_sharpe"]) >= 0.4
        ),
        "formal_evidence_all_passed": all(
            item.get("persistence") == "saved"
            and item.get("lookahead") == "passed"
            and item.get("execution_timing") == "passed"
            for item in formal
        ),
        f"full_beats_{control_label}_control": float(
            primary_relative["excess_hs300_annual"]
        ) > float(control_relative["excess_hs300_annual"]),
        "full_excess_annual_min": float(primary_relative["excess_hs300_annual"]) >= 0.08,
        "no_leverage_max_exposure": max_avg_exposure <= 1.0,
        "primary_core_excess": bool(defensive["hard_gates_pass"]),
        "primary_symmetric_capture_diagnostic": bool(symmetric["hard_gates_pass"]),
        f"recent_beats_{control_label}_control": float(
            primary_relative["excess_hs300_recent"]
        ) > float(control_relative["excess_hs300_recent"]),
        "recent_excess_annual_positive": float(primary_relative["excess_hs300_recent"]) > 0.0,
        stress_key: stress_excess >= float(gates[stress_key]),
        "upside_capture_min_defensive": (
            _number(primary_relative.get("upside_capture")) is not None
            and float(primary_relative["upside_capture"]) > 0.0
        ),
        f"validation_beats_{control_label}_control": float(
            primary_relative["validation_excess_hs300_annual"]
        ) > float(control_relative["validation_excess_hs300_annual"]),
        "validation_excess_noise_floor": float(
            primary_relative["validation_excess_hs300_annual"]
        ) >= -0.02,
    }
    failed = [name for name, passed in checks.items() if not passed]
    table: list[dict[str, Any]] = []
    for spec in _gate_table_specs(control_label, gates):
        check = str(spec["check"])
        keys = list(spec["prereg_keys"])
        kind = str(spec["kind"])
        threshold = spec["threshold"]
        operator = str(spec["operator"])
        if kind == "relative":
            metric = str(spec["metric"])
            value = primary_relative.get(metric)
            number = _number(value)
            if number is None:
                margin = None
            elif operator in {">=", ">"}:
                margin = number - float(threshold)
            elif operator in {"<=", "<"}:
                margin = float(threshold) - number
            else:
                margin = None
            row = {
                "check": check,
                "prereg_keys": keys,
                "kind": "relative",
                "metric": metric,
                "value": value,
                "threshold": threshold,
                "operator": operator,
                "margin_vs_threshold": round(margin, 10) if margin is not None else None,
                "pass": bool(checks[check]),
                "gap": ("PASS by " if margin is not None and margin >= 0 else "FAIL by ")
                + (f"{margin:+.4f}" if margin is not None else "UNKNOWN"),
            }
            if metric in {
                "excess_hs300_annual",
                "excess_hs300_recent",
                "validation_excess_hs300_annual",
            } and number is not None:
                row["display"] = f"{number:+.2%}"
            else:
                row["display"] = _fmt_value(value)
        elif kind == "comparator":
            window = str(spec["window"])
            primary = _window_metric(primary_relative, window)
            control = _window_metric(control_relative, window)
            spread = primary - control
            row = {
                "check": check,
                "prereg_keys": keys,
                "kind": "comparator",
                "window": window,
                "primary_value": round(primary, 10),
                "control_value": round(control, 10),
                "spread": round(spread, 10),
                "threshold": 0.0,
                "operator": operator,
                "margin_vs_threshold": round(spread, 10),
                "pass": bool(checks[check]),
                "gap": ("PASS by " if spread > 0 else "FAIL by ") + f"{spread:+.4f}",
                "display": f"{primary:+.2%} vs {control:+.2%} (spread {spread:+.2%})",
            }
        elif kind == "boolean":
            row = {
                "check": check,
                "prereg_keys": keys,
                "kind": "boolean",
                "value": bool(checks[check]),
                "threshold": True,
                "operator": "==",
                "margin_vs_threshold": None,
                "pass": bool(checks[check]),
                "gap": "PASS" if checks[check] else "FAIL",
                "display": str(bool(checks[check])).lower(),
            }
        elif kind == "stress":
            margin = stress_excess - float(threshold)
            row = {
                "check": check,
                "prereg_keys": keys,
                "kind": "stress",
                "value": round(stress_excess, 8),
                "threshold": threshold,
                "operator": operator,
                "margin_vs_threshold": round(margin, 10),
                "pass": bool(checks[check]),
                "gap": ("PASS by " if margin >= 0 else "FAIL by ") + f"{margin:+.4f}",
                "display": f"{stress_excess:+.2%}",
            }
        elif kind == "exposure":
            margin = float(threshold) - max_avg_exposure
            row = {
                "check": check,
                "prereg_keys": keys,
                "kind": "exposure",
                "value": round(max_avg_exposure, 8),
                "threshold": threshold,
                "operator": operator,
                "margin_vs_threshold": round(margin, 10),
                "pass": bool(checks[check]),
                "gap": ("PASS by " if margin >= 0 else "FAIL by ") + f"{margin:+.4f}",
                "display": f"{max_avg_exposure:.4f}",
            }
        else:
            raise RuntimeError(f"unknown gate kind: {kind}")
        table.append(row)
    if len(table) != 14:
        raise RuntimeError("R636 gate table row count mismatch")
    failed_details = [
        {
            "gate": row["check"],
            "prereg_keys": row["prereg_keys"],
            "display": row["display"],
            "threshold": row["threshold"],
            "gap": row["gap"],
        }
        for row in table
        if not row["pass"]
    ]
    return {
        "primary_variant": primary_variant,
        "control_variant": control_variant,
        "checks": checks,
        "failed": failed,
        "pass": not failed,
        "table": table,
        "failed_details": failed_details,
        "primary_defensive_gate": defensive,
        "primary_symmetric_gate": symmetric,
        "stress_3x_excess_annual": round(stress_excess, 8),
        "max_avg_exposure_all_full_runs": round(max_avg_exposure, 8),
    }


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _window_metric(metrics: dict[str, Any], window: str) -> float:
    if window == "full":
        return float(metrics["excess_hs300_annual"])
    if window == "recent":
        return float(metrics["excess_hs300_recent"])
    if window == "validation":
        return float(metrics["validation_excess_hs300_annual"])
    raise RuntimeError(f"unknown window: {window}")


def _fmt_value(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, (int, float)):
        return f"{float(value):+.4f}"
    return str(value)


def _public_run(run: dict[str, Any]) -> dict[str, Any]:
    return {
        "label": run["label"],
        "start": run["start"],
        "end": run["end"],
        "cost": run["cost"],
        "stats": run["stats"],
        "trade_count": run["trade_count"],
        "formal_evidence": run["formal_evidence"],
        "manifest_sha256": run["manifest_sha256"],
        "run_id": run["run_id"],
        "metrics": run["metrics"],
    }


def _variant_public(variant: str, runs: dict[str, dict[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for window, costs in _constants()["costs"].items():
        result[window] = {
            cost: _public_run(runs[f"{variant}|{window}|{cost}"]) for cost in costs
        }
    return result


def _static_control_consistency(
    runs: dict[str, dict[str, Any]], actual_relative: dict[str, Any]
) -> dict[str, Any]:
    r630 = json.loads(_paths()["r630_result"].read_text(encoding="utf-8"))
    expected_variants = r630["metrics"]["variants"]["static_equal"]
    rows: list[dict[str, Any]] = []
    mismatches: list[str] = []
    for window, costs in _constants()["costs"].items():
        for cost in costs:
            actual = runs[f"static13_control|{window}|{cost}"]
            expected = expected_variants[window][cost]
            stats_equal = actual["stats"] == expected["stats"]
            trade_equal = int(actual["trade_count"]) == int(expected["trade_count"])
            metrics_equal = actual["metrics"] == expected["metrics"]
            if not stats_equal:
                mismatches.append(f"{window}|{cost}|stats")
            if not trade_equal:
                mismatches.append(f"{window}|{cost}|trade_count")
            if not metrics_equal:
                mismatches.append(f"{window}|{cost}|metrics")
            rows.append(
                {
                    "window": window,
                    "cost": cost,
                    "stats_equal": stats_equal,
                    "trade_count_equal": trade_equal,
                    "metrics_equal": metrics_equal,
                    "actual_stats": actual["stats"],
                    "expected_stats": expected["stats"],
                    "actual_trade_count": actual["trade_count"],
                    "expected_trade_count": expected["trade_count"],
                    "actual_excess_hs300_annual": actual["metrics"].get("excess_hs300_annual"),
                    "expected_excess_hs300_annual": expected["metrics"].get("excess_hs300_annual"),
                }
            )
    if len(rows) != 9:
        raise RuntimeError("R636 static control comparison row count != 9")
    if mismatches:
        raise RuntimeError(f"R636 static13 control does not reproduce R630: {mismatches}")
    expected_relative = r630["metrics"]["control_relative_metrics"]
    if actual_relative != expected_relative:
        mismatches.append("control_relative_metrics")
    return {
        "pass": not mismatches,
        "compared_run_count": len(rows),
        "mismatches": mismatches,
        "expected_r630_static_relative": expected_relative,
        "actual_r630_static_relative": actual_relative,
        "r630_static_relative_equal": actual_relative == expected_relative,
        "rows": rows,
    }


def _relative_metrics_for_variant(
    variant: str,
    runs: dict[str, dict[str, Any]],
    hs300: dict[str, float],
    equal_weight: dict[str, float],
) -> dict[str, Any]:
    return _r578()._relative_metrics(
        runs[f"{variant}|full|2x"],
        runs[f"{variant}|recent|2x"],
        runs[f"{variant}|validation|2x"],
        hs300,
        equal_weight,
    )


def _three_way_comparison(relative: dict[str, Any]) -> dict[str, Any]:
    r630 = json.loads(_paths()["r630_result"].read_text(encoding="utf-8"))
    r635 = json.loads(_paths()["r635_result"].read_text(encoding="utf-8"))
    r630_static = r630["metrics"]["control_relative_metrics"]
    r630_conditional = r630["metrics"]["relative_metrics"]
    r635_ep = r635["metrics"]["relative_metrics"]["static13_plus_ep_roe_pb"]

    def row(label: str, values: dict[str, Any]) -> dict[str, Any]:
        validation = values.get("validation_excess_hs300_annual")
        return {
            "label": label,
            "full_excess_hs300_annual": values.get("excess_hs300_annual"),
            "validation_excess_hs300_annual": validation,
            "recent_excess_hs300": values.get("excess_hs300_recent"),
            "excess_sharpe": values.get("excess_sharpe"),
            "downside_capture": values.get("downside_capture"),
            "upside_capture": values.get("upside_capture"),
            "validation_gap_to_noise_floor": (
                round(float(validation) - (-0.02), 10)
                if validation is not None
                else None
            ),
        }

    rows = [
        row("R630 static13", r630_static),
        row("R630 conditional_equal", r630_conditional),
        row("R635 static13+EP", r635_ep),
    ]
    for variant in _constants()["conditional_variants"]:
        rows.append(row(f"R636 {variant}", relative[variant]))
    by_label = {item["label"]: item for item in rows}
    deltas = {}
    for variant in _constants()["conditional_variants"]:
        value = float(relative[variant]["validation_excess_hs300_annual"])
        deltas[variant] = {
            "vs_r630_static": round(value - float(r630_static["validation_excess_hs300_annual"]), 10),
            "vs_r630_conditional": round(value - float(r630_conditional["validation_excess_hs300_annual"]), 10),
            "vs_r635_ep": round(value - float(r635_ep["validation_excess_hs300_annual"]), 10),
            "gap_to_minus_2pct": round(value - (-0.02), 10),
        }
    return {
        "baseline_cost": "2x",
        "noise_floor": -0.02,
        "rows": rows,
        "validation_deltas": deltas,
        "sources": {
            "r630_result_sha256": sha256(_paths()["r630_result"]),
            "r635_result_sha256": sha256(_paths()["r635_result"]),
        },
    }


def _comparison_vs_r630(variants: dict[str, Any]) -> list[dict[str, Any]]:
    r630 = json.loads(_paths()["r630_result"].read_text(encoding="utf-8"))
    base = r630["metrics"]["variants"]["static_equal"]
    rows: list[dict[str, Any]] = []
    for variant in _constants()["variants"]:
        for window, costs in _constants()["costs"].items():
            for cost in costs:
                actual = variants[variant][window][cost]["metrics"]
                expected = base[window][cost]["metrics"]
                actual_window_excess = actual.get("excess_hs300_annual")
                expected_window_excess = expected.get("excess_hs300_annual")
                rows.append(
                    {
                        "variant": variant,
                        "window": window,
                        "cost": cost,
                        "window_excess_hs300_annual": actual_window_excess,
                        "r630_static_window_excess_hs300_annual": expected_window_excess,
                        "delta_window_excess_hs300_annual": (
                            round(actual_window_excess - expected_window_excess, 8)
                            if actual_window_excess is not None
                            and expected_window_excess is not None
                            else None
                        ),
                        "excess_sharpe": actual.get("excess_sharpe"),
                        "r630_static_excess_sharpe": expected.get("excess_sharpe"),
                        "downside_capture": actual.get("downside_capture"),
                        "upside_capture": actual.get("upside_capture"),
                    }
                )
    return rows


def _publish_with_retry(*, result: ResearchResultEnvelope, markdown: str) -> Any:
    """发布结果；R637 并行写 ledger 时按 5-30s 退避最多 10 次。"""
    for attempt in range(10):
        try:
            return publish_research_artifacts(
                _paths()["data"],
                preregistration_path=_paths()["prereg"],
                result=result,
                markdown=markdown,
                operation="r636_conditional_extension_interaction_published",
            )
        except FileLockUnavailableError:
            if attempt == 9:
                raise
            delay = min(30, 5 * (attempt + 1))
            print(
                f"R636: research ledger lock busy; retry {attempt + 2}/10 in {delay}s",
                file=sys.stderr,
                flush=True,
            )
            time.sleep(delay)
    raise RuntimeError("unreachable")


def run_study(root: Path = ROOT) -> dict[str, Any]:
    root = Path(root)
    binding = _verify_binding(root, with_prepared=True)
    universe = binding["universe"]
    candidate_panel = binding["candidate_panel"]
    runtime_fixed = binding["runtime_fixed"]
    service = binding["service"]
    prepared_by_window = binding["prepared_by_window"]
    coverage = binding["coverage"]
    hs300 = _r554()._load_hs300_returns(service)
    equal_weight = _r554()._load_equal_weight_returns(candidate_panel)
    runs: dict[str, dict[str, Any]] = {}
    for variant in _constants()["variants"]:
        for window, costs in _constants()["costs"].items():
            score_field = _constants()["score_fields"][variant]
            start, end = _constants()["windows"][window]
            for cost in costs:
                label = f"r636_{variant}_{window}_{cost}"
                print(f"R636: running {label}", flush=True)
                run = _r578()._run_window(
                    runtime_fixed,
                    service,
                    prepared_by_window[window],
                    score_field=score_field,
                    sizing="equal",
                    start=start,
                    end=end,
                    cost_label=cost,
                    label=label,
                )
                manifest_path = _paths()["data"] / run["formal_evidence"]["manifest_path"]
                manifest_sha = sha256(manifest_path)
                if manifest_sha != run["formal_evidence"]["manifest_sha256"]:
                    raise RuntimeError(f"R636 manifest hash changed: {manifest_path}")
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                manifest_runtime = manifest.get("runtime") or {}
                frozen_runtime = binding["runtime_code_binding"]
                if manifest_runtime.get("code_sha256") != frozen_runtime["code_sha256"]:
                    raise RuntimeError(f"R636 run code bundle mismatch: {manifest_path}")
                if manifest_runtime.get("code_files") != frozen_runtime["files"]:
                    raise RuntimeError(f"R636 run code files mismatch: {manifest_path}")
                run["manifest_path"] = run["formal_evidence"]["manifest_path"]
                run["manifest_sha256"] = manifest_sha
                run["run_id"] = run["formal_evidence"]["run_id"]
                run["metrics"] = _r630()._run_metrics(run, hs300, equal_weight)
                runs[f"{variant}|{window}|{cost}"] = run
    if len(runs) != 36:
        raise RuntimeError(f"R636 run count {len(runs)} != 36")
    relative: dict[str, Any] = {}
    for variant in _constants()["variants"]:
        relative[variant] = _relative_metrics_for_variant(variant, runs, hs300, equal_weight)
    control_consistency = _static_control_consistency(runs, relative["static13_control"])
    variants = {
        variant: _variant_public(variant, runs) for variant in _constants()["variants"]
    }
    gates: dict[str, Any] = {}
    mirror_gates: dict[str, Any] = {}
    for variant in _constants()["conditional_variants"]:
        gates[variant] = _evaluate_gate(
            runs,
            variant,
            "static13_control",
            relative[variant],
            relative["static13_control"],
            hs300,
            equal_weight,
            _gate_definitions(),
            "static13",
        )
        mirror_gates[variant] = _evaluate_gate(
            runs,
            "static13_control",
            variant,
            relative["static13_control"],
            relative[variant],
            hs300,
            equal_weight,
            _mirror_gate_definitions(),
            "extension",
        )
    all_primary_pass = all(gates[v]["pass"] for v in _constants()["conditional_variants"])
    conclusion = "diagnostic_only" if all_primary_pass else "rejected"
    receipt = build_standard_validation_receipt(
        scientific_design()["standard_validation"]["gbm"],
        scientific_design()["standard_validation"]["parameter_mc"],
        artifacts=[],
    )
    checked = check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
    if not checked["pass"]:
        raise RuntimeError(f"R636 standard validation failed: {checked['errors']}")
    negative: list[str] = []
    for variant, gate in gates.items():
        if gate["failed"]:
            negative.append(
                f"{variant} rejected: "
                + "; ".join(
                    f"{row['gate']}={row['display']} ({row['gap']})"
                    for row in gate["failed_details"]
                )
            )
        else:
            negative.append(f"{variant}: all 14 primary checks passed (diagnostic only)")
    for variant, gate in mirror_gates.items():
        if gate["failed"]:
            negative.append(
                f"mirror static13_control vs {variant}: "
                + "; ".join(
                    f"{row['gate']}={row['display']} ({row['gap']})"
                    for row in gate["failed_details"]
                )
            )
    window_comparison = _comparison_vs_r630(variants)
    three_way = _three_way_comparison(relative)
    generated_at = datetime.now().astimezone().isoformat(timespec="seconds")
    metrics: dict[str, Any] = {
        "design": scientific_design(),
        "universe": universe,
        "coverage": coverage,
        "variants": variants,
        "relative_metrics": relative,
        "control_relative_metrics": relative["static13_control"],
        "mirror_relative_metrics": relative["static13_control"],
        "gate": gates,
        "mirror_gate": mirror_gates,
        "research_gate_conclusion": {
            variant: ("passed_all_14_checks_diagnostic_only" if gates[variant]["pass"] else "rejected")
            for variant in _constants()["conditional_variants"]
        },
        "mirror_research_gate_conclusion": {
            variant: (
                "static13_control_passed_all_14_checks_diagnostic_only"
                if mirror_gates[variant]["pass"]
                else "static13_control_rejected"
            )
            for variant in _constants()["conditional_variants"]
        },
        "window_comparison": window_comparison,
        "three_way_comparison": three_way,
        "static_control_consistency": control_consistency,
        "candidate_factor_binding": binding["candidate_factor_binding"],
        "score_diagnostics": binding["score_diagnostics"],
        "snapshot_binding": binding["snapshot_binding"],
        "prepared_matrix_binding": binding["prepared_matrix"],
        "score_binding": binding["score_binding"],
        "runtime_code_binding": binding["runtime_code_binding"],
        "source_artifact_binding": binding["source_artifact_binding"],
        "standard_validation": receipt,
        "run_count": 36,
        "run_matrix": _run_matrix_document(),
        "run_manifests": [
            {
                "variant": variant,
                "window": window,
                "cost": cost,
                "run_id": runs[f"{variant}|{window}|{cost}"]["run_id"],
                "manifest_path": runs[f"{variant}|{window}|{cost}"]["manifest_path"],
                "manifest_sha256": runs[f"{variant}|{window}|{cost}"]["manifest_sha256"],
            }
            for variant in _constants()["variants"]
            for window, costs in _constants()["costs"].items()
            for cost in costs
        ],
        "max_avg_exposure_all_full_runs": max(
            gate["max_avg_exposure_all_full_runs"] for gate in gates.values()
        ),
    }
    gate_results: dict[str, Any] = {
        "control_variant": "static13_control",
        "primary_variants": list(_constants()["conditional_variants"]),
        "variant_gates": gates,
        "mirror_gates": mirror_gates,
        "checks": {v: gates[v]["checks"] for v in gates},
        "failed": {v: gates[v]["failed"] for v in gates},
        "pass": {v: gates[v]["pass"] for v in gates},
        "gate_definitions": _gate_definitions(),
        "mirror_gate_definitions": _mirror_gate_definitions(),
        "gate_table_row_count": 14,
        "prereg_gate_key_count": len(_gate_definitions()),
        "static_control_consistency": control_consistency,
        "research_gate_conclusion": metrics["research_gate_conclusion"],
        "mirror_research_gate_conclusion": metrics["mirror_research_gate_conclusion"],
    }
    payload_for_md = {
        "research_id": "R636",
        "conclusion": conclusion,
        "research_gate_conclusion": metrics["research_gate_conclusion"],
        "mirror_research_gate_conclusion": metrics["mirror_research_gate_conclusion"],
        "metrics": metrics,
        "gate_results": gate_results,
        "known_limits": _known_limits(),
        "negative_knowledge": negative,
        "generated_at": generated_at,
    }
    result = ResearchResultEnvelope.model_validate(
        {
            "schema_version": 1,
            "research_id": "R636",
            "research_type": RESEARCH_TYPE,
            "runner": "scripts/research_r636_conditional_extension_interaction.py",
            "runner_sha256": sha256(Path(__file__).resolve()),
            "preregistration_sha256": binding["preregistration_sha256"],
            "generated_at": generated_at,
            "conclusion": conclusion,
            "gate_results": gate_results,
            "metrics": metrics,
            "source_result_hashes": [
                sha256(_paths()["r630_result"]),
                sha256(_paths()["r634a_result"]),
                sha256(_paths()["r635_result"]),
            ],
            "formal_evidence": None,
            "known_limits": _known_limits(),
            "negative_knowledge": negative,
            "output_policy": {
                "active_version": None,
                "orders_generated": False,
                "paper_target_generated": False,
                "production_enabled": False,
            },
        }
    )
    published = _publish_with_retry(
        result=result,
        markdown=_render_markdown(payload_for_md),
    )
    return {
        **result.model_dump(mode="json"),
        "published": published.__dict__,
        "metrics": metrics,
        "gate_results": gate_results,
        "runs": runs,
    }


def _fmt_percent(value: Any) -> str:
    if value is None:
        return "null"
    return f"{float(value):+.2%}"


def _fmt_num(value: Any) -> str:
    if value is None:
        return "null"
    return f"{float(value):+.4f}"


def _render_markdown(payload: dict[str, Any]) -> str:
    metrics = payload["metrics"]
    gate_results = payload["gate_results"]
    c = _constants()
    lines = [
        "# R636 — 宏观门控 × 扩展评分（EP / log_amount）交互验证",
        "",
        "> 研究类型：`diagnostic_simulation`。`universe_policy=fixed_current_constituents`，`historical_pit_claim=false`。",
        "> 纯历史数据截止 `2026-11-05`；无前向采集、同步、定时、网络、订单或 active version。",
        f"> 结论：`{payload['conclusion']}`。",
        "",
        "## 结论摘要",
        "",
        f"- 固定池直接复用 R630：{metrics['universe']['summary']['selected_count']} 只；symbol hash `{metrics['universe']['selected_symbols_sha256']}`。",
        f"- R630 static13 control 9-run 逐位一致性：`{metrics['static_control_consistency']['pass']}`。",
        f"- R578 conditional score 重建：null_mismatch={metrics['score_diagnostics']['r578_score_reconstruction']['null_mismatch_rows']}，"
        f"max_abs_diff={metrics['score_diagnostics']['r578_score_reconstruction']['max_abs_difference_vs_r630_score']}。",
    ]
    for variant in c["conditional_variants"]:
        gate = gate_results["variant_gates"][variant]
        lines.append(
            f"- `{variant}`：14 条 gate {sum(1 for v in gate['checks'].values() if v)} 通过 / "
            f"{sum(1 for v in gate['checks'].values() if not v)} 失败；"
            f"结论 `{gate_results['research_gate_conclusion'][variant]}`。"
        )
    lines += [
        "",
        "## 条件注入语义（R578 真实结构）",
        "",
        "- R578 的 `score` **不是** 对 `core_score` 做标量乘数，而是逐核心因子的二元选择门控：每个核心因子沿用 R577A 已确认 pair 的宏观状态多数投票。",
        "- `support = sum(pair vote, 宏观状态为 null 时计 0) / 该因子的 confirmed pair 数`；`support >= 0.5` 的核心因子进入等权 composite。",
        "- 活跃核心因子数 `< 2` 时 fallback：13 个核心因子全部权重 1；此时 R578 `score` 与 13 因子 `core_score` 一致。",
        "- 新因子没有 pair，不能参与投票；本研究的显式冻结注入方式是：新因子以权重 1 常开进入底层等权 composite。",
        "- 因此 `conditional_ep` / `conditional_log_amount` / `conditional_ep_log_amount` 在门控活跃期 = 活跃核心因子 rank 与新因子 rank 的等权均值；fallback 期 = 含新因子的 extended core_score。",
        "- 本注入没有重训 pair、没有改变 support 阈值 0.5、没有改变 `MIN_ACTIVE_FACTORS=2`，也没有改变 null-as-zero 语义。",
        f"- fallback 频率（按评估窗口）：{_fmt_fallback(metrics['score_diagnostics']['fallback_by_window'])}。",
        "",
        "## 4 variant × 窗口 × 成本数字",
        "",
        "| variant | window | cost | total_return | annual_return | sharpe | max_drawdown | excess_hs300_annual | excess_hs300_recent | validation_excess_hs300_annual | excess_sharpe | downside_capture | upside_capture |",
        "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for variant in c["variants"]:
        for window, costs in c["costs"].items():
            for cost in costs:
                row = metrics["variants"][variant][window][cost]
                stats = row["stats"]
                m = row["metrics"]
                lines.append(
                    f"| {variant} | {window} | {cost} | {_fmt_percent(stats.get('total_return'))} | {_fmt_percent(stats.get('annual_return'))} | "
                    f"{_fmt_num(stats.get('sharpe'))} | {_fmt_percent(stats.get('max_drawdown'))} | "
                    f"{_fmt_percent(m.get('excess_hs300_annual'))} | {_fmt_percent(m.get('excess_hs300_recent'))} | "
                    f"{_fmt_percent(m.get('validation_excess_hs300_annual'))} | {_fmt_num(m.get('excess_sharpe'))} | "
                    f"{_fmt_num(m.get('downside_capture'))} | {_fmt_num(m.get('upside_capture'))} |"
                )
    lines += ["", "## 三方对照（2x 基础成本）", "", "| 项目 | full excess | validation excess | recent excess | validation 距 -2% 底线 |", "| --- | ---: | ---: | ---: | ---: |"]
    for row in metrics["three_way_comparison"]["rows"]:
        lines.append(
            f"| {row['label']} | {_fmt_percent(row['full_excess_hs300_annual'])} | "
            f"{_fmt_percent(row['validation_excess_hs300_annual'])} | {_fmt_percent(row['recent_excess_hs300'])} | "
            f"{_fmt_percent(row['validation_gap_to_noise_floor'])} |"
        )
    lines += ["", "### validation 相对差异", "", "| variant | vs R630 static | vs R630 conditional | vs R635 EP |", "| --- | ---: | ---: | ---: |"]
    for variant, delta in metrics["three_way_comparison"]["validation_deltas"].items():
        lines.append(
            f"| {variant} | {_fmt_percent(delta['vs_r630_static'])} | "
            f"{_fmt_percent(delta['vs_r630_conditional'])} | {_fmt_percent(delta['vs_r635_ep'])} |"
        )
    lines += ["", "## 逐 variant 14 gate 判定", ""]
    for variant in c["conditional_variants"]:
        lines += [
            f"### {variant}",
            "",
            "| check | value | threshold | operator | result |",
            "| --- | ---: | ---: | --- | --- |",
        ]
        for row in gate_results["variant_gates"][variant]["table"]:
            lines.append(
                f"| {row['check']} | {row.get('display', row.get('value'))} | {row['threshold']} | {row['operator']} | {'PASS' if row['pass'] else 'FAIL'} |"
            )
        lines += ["", "**mirror（static13_control 作 primary）失败项：** " + (
            ", ".join(gate_results["mirror_gates"][variant]["failed"]) or "无"
        ), ""]
    lines += [
        "## 控制一致性",
        "",
        f"- R630 static_equal 9 run 对比：pass={metrics['static_control_consistency']['pass']}，"
        f"mismatches={metrics['static_control_consistency']['mismatches']}。",
        f"- 13 因子 core_score 重算：null_mismatch={metrics['score_diagnostics']['core_reconstruction']['null_mismatch_rows']}，"
        f"max_abs_diff={metrics['score_diagnostics']['core_reconstruction']['max_abs_difference_vs_r630_core_score']}。",
        f"- R578 conditional score 重算：null_mismatch={metrics['score_diagnostics']['r578_score_reconstruction']['null_mismatch_rows']}，"
        f"max_abs_diff={metrics['score_diagnostics']['r578_score_reconstruction']['max_abs_difference_vs_r630_score']}。",
        "",
        "## 因子绑定",
        "",
        f"- EP：`uf_ep_roe_pb`，custom file sha256 `{metrics['candidate_factor_binding']['factors']['uf_ep_roe_pb']['custom_file_sha256']}`，definition fingerprint `{metrics['candidate_factor_binding']['factors']['uf_ep_roe_pb']['definition_fingerprint']}`，sign=+1。",
        f"- log_amount：definition fingerprint `{metrics['candidate_factor_binding']['factors']['log_amount']['definition_fingerprint']}`，sign={metrics['candidate_factor_binding']['factors']['log_amount']['frozen_orientation_sign']}（{metrics['candidate_factor_binding']['factors']['log_amount']['frozen_orientation_source']}）。",
        "- R634A 明确提示：log_amount validation 增量 IC 近零（+0.000161）且 scale_free=false，本组合变体不假定其有效。",
        "",
        "## 哈希与证据",
        "",
        f"- runner SHA-256：`{sha256(Path(__file__).resolve())}`。",
        f"- preregistration SHA-256：`{verify_sidecar(_paths()['prereg'])}`。",
        f"- prepared matrix full close：`{metrics['prepared_matrix_binding']['full']['close_sha256']}`。",
        "- 36 个 run manifest 已写入 `metrics.run_manifests`。",
        "",
        "## 已知限制",
        "",
    ]
    for item in payload["known_limits"]:
        lines.append(f"- {item}")
    lines += ["", "## 负知识", ""]
    for item in payload.get("negative_knowledge", []):
        lines.append(f"- {item}")
    lines.append("")
    return "\n".join(lines)


def _fmt_fallback(value: dict[str, Any]) -> str:
    parts = []
    for window, item in value.items():
        share = item.get("fallback_share")
        parts.append(
            f"{window}={item['fallback_rows']}/{item['rows']}"
            + (f" ({share:.2%})" if isinstance(share, (int, float)) else "")
        )
    return "; ".join(parts)


def _write_attempt(error: BaseException) -> Path:
    path = _paths()["attempt"]
    payload = {
        "schema_version": 1,
        "research_id": "R636",
        "round": "R636",
        "attempt": 1,
        "status": "attempt_1_failed_before_result_publication",
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "failed_stage": "runtime_static_control_or_publication",
        "failure": f"{type(error).__name__}: {error}",
        "traceback": traceback.format_exc(),
        "attempted_preregistration": RESEARCH_PREREGISTRATION,
        "attempted_preregistration_sha256": None,
        "attempted_runner_sha256": sha256(Path(__file__).resolve()),
        "impact": {"result_published": False},
        "original_preregistration_remains_immutable": True,
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
    }
    try:
        payload["attempted_preregistration_sha256"] = verify_sidecar(_paths()["prereg"])
    except Exception:
        pass
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    _write_immutable(path, raw)
    return path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument("--design-check", action="store_true")
    args = parser.parse_args()
    if args.freeze_preregistration:
        path = freeze_preregistration(ROOT)
        print(
            json.dumps(
                {
                    "preregistration": str(path.relative_to(ROOT)),
                    "preregistration_sha256": verify_sidecar(path),
                    "runner_sha256": sha256(Path(__file__).resolve()),
                },
                ensure_ascii=False,
            )
        )
        return 0
    if args.design_check:
        print(json.dumps(design_check(ROOT), ensure_ascii=False, indent=2, sort_keys=True, default=str))
        return 0
    if args.preflight:
        print(json.dumps(preflight(ROOT), ensure_ascii=False, indent=2, sort_keys=True, default=str))
        return 0
    if _paths()["result"].exists() or _paths()["markdown"].exists():
        raise FileExistsError("R636 result already exists; refusing overwrite")
    try:
        payload = run_study(ROOT)
    except BaseException as exc:
        if not _paths()["result"].exists() and not _paths()["markdown"].exists():
            attempt = _write_attempt(exc)
            print(f"R636 failed; attempt record written to {attempt}", file=sys.stderr)
        raise
    print(
        json.dumps(
            {
                "research_id": "R636",
                "preregistration_sha256": payload["preregistration_sha256"],
                "result_sha256": payload["published"]["result_sha256"],
                "markdown_sha256": payload["published"]["markdown_sha256"],
                "ledger_record_id": payload["published"]["ledger_record_id"],
                "conclusion": payload["conclusion"],
                "research_gate_conclusion": payload["gate_results"]["research_gate_conclusion"],
                "mirror_research_gate_conclusion": payload["gate_results"]["mirror_research_gate_conclusion"],
                "static_control_consistency": payload["metrics"]["static_control_consistency"]["pass"],
                "gate_checks": {
                    v: payload["gate_results"]["variant_gates"][v]["checks"]
                    for v in _constants()["conditional_variants"]
                },
                "failed": {
                    v: payload["gate_results"]["variant_gates"][v]["failed"]
                    for v in _constants()["conditional_variants"]
                },
                "relative_metrics": {
                    v: {
                        key: payload["metrics"]["relative_metrics"][v][key]
                        for key in (
                            "excess_hs300_annual",
                            "excess_hs300_recent",
                            "validation_excess_hs300_annual",
                            "excess_sharpe",
                            "downside_capture",
                            "upside_capture",
                        )
                    }
                    for v in _constants()["variants"]
                },
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
