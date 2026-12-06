#!/usr/bin/env python3
"""R605: R578 组合的信号持有期（signal horizon）变体研究。

三个变体：
- h5_baseline: R578.build_score_panel 原样（R577A 73 对 h5 gating）
- h10_gated: 用 R603 horizon=10 的 31 个 finalist pair 重建 gating score
- h20_gated: 用 R603 horizon=20 的 45 个 finalist pair 重建 gating score

horizon 只影响哪些 pair 进入投票；因子 rank percentile、宏观 state 计算、
support>=0.5 激活、MIN_ACTIVE_FACTORS=2 fallback、null-as-zero 与 R578 完全一致。
本 runner 是 diagnostic_simulation，不产生 project_formal 结论。
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import statistics
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

from app.backtest import stats_v2  # noqa: E402
from app.factor_research.research_contract import (  # noqa: E402
    ResearchPreregistration,
    ResearchResultEnvelope,
    publish_research_artifacts,
)
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
)

# 合同声明：必须是字面量顶层赋值。
RESEARCH_ID = "R605"
RESEARCH_TYPE = "diagnostic_simulation"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r605_signal_horizon_portfolio_preregistration.json"
)
RUNNER = "scripts/research_r605_signal_horizon_portfolio.py"

DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = RESEARCH / "r605_signal_horizon_portfolio_result.json"
MARKDOWN = RESEARCH / "r605_signal_horizon_portfolio_result.md"

R578_RUNNER = ROOT / "scripts" / "research_r578_macro_gated_portfolio.py"
R578_PREREG = RESEARCH / "r578_macro_gated_portfolio_preregistration.json"
R578_RESULT = RESEARCH / "r578_macro_gated_portfolio_result.json"
R603_RUNNER = ROOT / "scripts" / "research_r603_macro_conditional_horizon_screen.py"
R603_PREREG = RESEARCH / "r603_macro_conditional_horizon_screen_preregistration.json"
R603_RESULT = RESEARCH / "r603_macro_conditional_horizon_screen_result.json"
R577A_RUNNER = ROOT / "scripts" / "research_r577a_pair_level_gate_amendment.py"
R577A_PREREG = RESEARCH / "r577a_pair_level_gate_amendment_preregistration.json"
R577A_RESULT = RESEARCH / "r577a_pair_level_gate_amendment_result.json"
R584_RUNNER = ROOT / "scripts" / "research_r584_financial_turnover_portfolio.py"
V3_TIMESERIES = DATA / "ext_data" / "alt_hs300_v3_2026_12_02" / "timeseries"
PIT_BUNDLE = RESEARCH / "r526_unified_pit_bundle_window"
MEMBERSHIP = PIT_BUNDLE / "daily_snapshots.parquet"
INDUSTRY = PIT_BUNDLE / "industry_history.parquet"

START = date(2022, 5, 5)
TRAIN_END = date(2024, 12, 31)
VALIDATION_START = date(2025, 1, 1)
VALIDATION_END = date(2025, 10, 13)
RECENT_START = date(2025, 10, 14)
END = date(2026, 11, 5)
WINDOWS = {
    "train": (START, TRAIN_END),
    "validation": (VALIDATION_START, VALIDATION_END),
    "recent": (RECENT_START, END),
}
COSTS = ("2x", "3x")
NW_LAG = 20
MAX_INCREMENTAL_P = 0.20
MAX_FDR_Q = 0.20
MAX_BASELINE_CORR = 0.95
VALIDATION_NOISE_FLOOR = -0.05
MAX_EXPOSURE = 1.0

VARIANT_IDS = ("h5_baseline", "h10_gated", "h20_gated")
ENHANCEMENT_VARIANTS = ("h10_gated", "h20_gated")
RESEARCH_CLASSIFICATION = "diagnostic_signal_horizon_variant"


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
R584 = _load_module("research_r584_financial_turnover_portfolio")
R542 = _load_module("research_r542_recent_failure_attribution")
R554 = _load_module("research_r554_industry_neutral_confirmation")
R576 = R578._load_module("research_r576_macro_conditional_ic")


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _canonical(value: Any) -> bytes:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")


def verify_sidecar(path: Path) -> str:
    side = Path(path).with_name(Path(path).name + ".sha256")
    if not Path(path).is_file() or not side.is_file():
        raise FileNotFoundError(path)
    parts = side.read_text(encoding="ascii").strip().split()
    if len(parts) != 2 or parts[1] != Path(path).name or parts[0] != sha256(path):
        raise RuntimeError(f"invalid sidecar: {path}")
    return parts[0]


def _write_immutable(path: Path, raw: bytes) -> None:
    if path.exists() or path.with_name(path.name + ".sha256").exists():
        raise FileExistsError(f"immutable artifact exists: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
    path.with_name(path.name + ".sha256").write_text(
        f"{hashlib.sha256(raw).hexdigest()}  {path.name}\n", encoding="ascii"
    )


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


def _load_r603_finalists() -> dict[int, list[dict[str, Any]]]:
    """从 R603 结果读取 horizon 10/20 finalist，并冻结 direction 映射。"""
    verify_sidecar(R603_RESULT)
    payload = json.loads(R603_RESULT.read_text(encoding="utf-8"))
    metrics = payload.get("metrics") or {}
    finalists = metrics.get("finalists")
    if not isinstance(finalists, list):
        # R603 当前发布的 finalists 在 gate_results.finalists；用 pair_results.pass_gate
        # 作为 fail-closed 重建路径。
        finalists = [
            row
            for row in (metrics.get("pair_results") or [])
            if bool(row.get("pass_gate"))
        ]
    gate_finalists = (payload.get("gate_results") or {}).get("finalists")
    if isinstance(gate_finalists, list):
        def _row_key(row: dict[str, Any]) -> tuple[str, str, int]:
            return (
                str(row["macro_id"]),
                str(row["factor_id"]),
                int(row["horizon"]),
            )

        if {_row_key(row) for row in finalists} != {_row_key(row) for row in gate_finalists}:
            raise RuntimeError("R603 finalist list disagrees with gate_results.finalists")

    result: dict[int, list[dict[str, Any]]] = {}
    for horizon, expected in ((10, 31), (20, 45)):
        rows = [row for row in finalists if int(row["horizon"]) == horizon]
        if len(rows) != expected:
            raise RuntimeError(
                f"R603 horizon={horizon} finalist count changed: {len(rows)} != {expected}"
            )
        normalized: list[dict[str, Any]] = []
        for row in rows:
            macro_id = str(row["macro_id"])
            factor_id = str(row["factor_id"])
            direction = str(row["direction"])
            ic_diff = float(row["ic_diff"])
            if factor_id not in R578.FACTOR_DIRECTIONS:
                raise RuntimeError(f"R603 factor not in R578 universe: {factor_id}")
            if direction not in {"high_state_better", "low_state_better"}:
                raise RuntimeError(
                    "R603 direction is not unambiguous: "
                    f"{macro_id} x {factor_id} = {direction}"
                )
            expected_direction = (
                "high_state_better"
                if ic_diff > 0
                else "low_state_better"
                if ic_diff < 0
                else None
            )
            if expected_direction is None or direction != expected_direction:
                raise RuntimeError(
                    "R603 direction does not match ic_diff sign: "
                    f"{macro_id} x {factor_id} direction={direction} ic_diff={ic_diff}"
                )
            normalized.append(
                {
                    "macro_id": macro_id,
                    "factor_id": factor_id,
                    "direction": direction,
                    "ic_diff": round(ic_diff, 8),
                }
            )
        normalized.sort(key=lambda row: (row["macro_id"], row["factor_id"]))
        result[horizon] = normalized
    return result


R603_PAIR_SETS = _load_r603_finalists()
H10_PAIRS = R603_PAIR_SETS[10]
H20_PAIRS = R603_PAIR_SETS[20]


def _pair_set_hash(pairs: list[dict[str, Any]]) -> str:
    return hashlib.sha256(_canonical(pairs)).hexdigest()


H10_PAIR_SHA256 = _pair_set_hash(H10_PAIRS)
H20_PAIR_SHA256 = _pair_set_hash(H20_PAIRS)


def _input_paths() -> dict[str, Path]:
    return {
        "r578_runner": R578_RUNNER,
        "r578_preregistration": R578_PREREG,
        "r578_result": R578_RESULT,
        "r603_runner": R603_RUNNER,
        "r603_preregistration": R603_PREREG,
        "r603_result": R603_RESULT,
        "r577a_runner": R577A_RUNNER,
        "r577a_preregistration": R577A_PREREG,
        "r577a_result": R577A_RESULT,
        "r584_runner": R584_RUNNER,
        "membership": MEMBERSHIP,
        "industry": INDUSTRY,
    }


def _input_hashes() -> dict[str, str]:
    hashes = {name: sha256(path) for name, path in _input_paths().items()}
    hashes["v3_timeseries"] = _tree_hash(V3_TIMESERIES)
    hashes["kline_daily_enriched"] = _tree_hash(DATA / "kline_daily_enriched")
    return hashes


def scientific_design() -> dict[str, Any]:
    return {
        "question": (
            "把 R578 的宏观门控 pair 集合替换为 R603 horizon=10 或 horizon=20 "
            "finalist 后，组合相对 HS300 的超额是否优于 R578 h5 baseline？"
        ),
        "hypothesis": (
            "R603 在 10/20 日持有期上验证的 conditional IC 差异如果具有组合可迁移性，"
            "则 horizon-specific gating score 应在 train 窗口改善，并通过预注册的"
            "validation/recent 稳健性门禁。"
        ),
        "audit_research_classification": RESEARCH_CLASSIFICATION,
        "contract_research_type": RESEARCH_TYPE,
        "baseline": {
            "id": "h5_baseline",
            "construction": "R578.build_score_panel 原样（73 对 h5 gating）",
            "source_result": str(R578_RESULT.relative_to(ROOT)),
        },
        "variants": list(VARIANT_IDS),
        "enhancement_variants": list(ENHANCEMENT_VARIANTS),
        "pair_sets": {
            "h10_gated": {
                "horizon": 10,
                "pair_count": len(H10_PAIRS),
                "pair_sha256": H10_PAIR_SHA256,
                "pairs": H10_PAIRS,
            },
            "h20_gated": {
                "horizon": 20,
                "pair_count": len(H20_PAIRS),
                "pair_sha256": H20_PAIR_SHA256,
                "pairs": H20_PAIRS,
            },
        },
        "direction_mapping": {
            "r603_direction_semantics": (
                "R603 direction 来自 ic_diff = mean_ic_high - mean_ic_low："
                "ic_diff>0 -> high_state_better；ic_diff<0 -> low_state_better"
            ),
            "r578_semantics": (
                "R578 support_fraction：high_state_better 在 state==1 投赞成票；"
                "low_state_better 在 state==0 投赞成票"
            ),
            "mapping_rule": "直接使用 R603 finalist 的 direction 字段，并断言其与 ic_diff 符号一致",
            "fail_closed": True,
            "r576_direction_check": "R576 result 的 direction 同样由 ic_diff 符号定义，语义一致",
        },
        "weighting_rule": (
            "factor support = 该 factor 的 active pair votes / 该 factor 的 pair 总数；"
            "support>=0.5 激活；n_active<MIN_ACTIVE_FACTORS=2 时全部 13 因子等权 fallback；"
            "null macro state 在 support 中按 0.0 计（null-as-zero）"
        ),
        "rank_rule": "因子 rank percentile 使用原始因子值按日期计算，与 R578 完全相同",
        "state_rule": (
            "R576.state_frame：宏观值 shift(1) 后按训练期中位数拆 low/high；"
            "horizon 只影响 pair 集合，不改变 state 计算"
        ),
        "signal_horizon_usage": "R603 finalist pair 集合按 horizon 选择；R578 执行参数不变",
        "windows": {name: [str(start), str(end)] for name, (start, end) in WINDOWS.items()},
        "execution": {
            "matching": "open_t+1",
            "max_positions": R578.MAX_POSITIONS,
            "max_hold_days": R578.MAX_HOLD_DAYS,
            "industry_cap": R578.INDUSTRY_CAP,
            "stop_loss": R578.STOP_LOSS,
            "cost_multiplier": 2,
            "cost_stress_multiplier": 3,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "gates": {
            "train_excess_hs300_delta_positive": True,
            "train_nw_p_max": MAX_INCREMENTAL_P,
            "train_bh_fdr_q_max": MAX_FDR_Q,
            "bh_family": "3 variants: baseline reference p=1 plus two enhancement variants",
            "baseline_correlation_max": MAX_BASELINE_CORR,
            "validation_excess_annual_min": VALIDATION_NOISE_FLOOR,
            "recent_excess_annual_positive": True,
            "max_exposure_max": MAX_EXPOSURE,
            "formal_evidence_required": True,
            "formal_evidence_scope": "all six runs: train/validation/recent x 2x/3x",
            "recent_usage": "pre-registered robustness gate only; not used for pair selection or parameter fitting",
            "known_limits": [
                "R605 是 diagnostic_simulation，不是 project_formal；不改变 R578 的 admitted_for_research 状态。",
                "R603 h10/h20 finalist 与 h5 的 73 对高度重叠（h10 31/31、h20 32/45），变体与 baseline 可能高度相关。",
                "BH 家族只有 3 个 p 值（baseline p=1，有效 2 个检验），q=p×3/rank 相对宽松但已预注册。",
                "recent 是非独立 OOS，只作为预注册稳健性 gate，不参与 pair 集合选择或权重拟合。",
                "null-as-zero 语义与 R578 一致；R599 已审计其与 null-aware 的差异。",
                "R603 finalist 在 v4 数据上验证，R605 组合面板使用 R578 的 v3 数据；这是跨数据集迁移假设。",
                "R581/R587C 价格面板仍保留 PIT 幸存者偏差限制。",
                "不产生 active version、orders、paper target、leverage 或 production enablement。",
            ],
        },
        "standard_validation": {
            "schema_version": 1,
            "suite_version": "v1",
            "gbm": {
                "required": False,
                "status": "not_applicable",
                "reason": "诊断组合变体不产生 GBM 标准验证声明。",
            },
            "parameter_mc": {
                "required": False,
                "status": "not_applicable",
                "reason": "pair 集合来自 R603 预注册 finalist，不是本轮参数搜索。",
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
    root = Path(root)
    if PREREG.exists() or PREREG.with_name(PREREG.name + ".sha256").exists():
        raise FileExistsError(PREREG)
    for path in (R578_PREREG, R603_PREREG, R577A_PREREG):
        verify_sidecar(path)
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
        "data_source": "project_data_v3_r578_panel_with_r603_horizon_finalists",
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
            "h5_baseline is exactly R578.build_score_panel score panel",
            "R603 h10/h20 finalists are frozen with pair-set hashes and direction mapping",
            "direction mapping is direct and asserted against ic_diff sign",
            "horizon affects only pair membership, not factor rank or macro state computation",
            "support>=0.5, MIN_ACTIVE_FACTORS=2 fallback, null-as-zero match R578",
            "execution parameters are fixed to R578 defaults",
            "BH is over three variant p-values; baseline reference p=1",
            "recent is a pre-registered robustness gate, not a pair-selection input",
            "no R578/R603/R577A/other published file is modified",
            "no active version, orders, paper target, or production output",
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
        raise RuntimeError("R605 runner hash changed")
    for name, expected in _input_hashes().items():
        if prereg["input_hashes"].get(name) != expected:
            raise RuntimeError(f"R605 input changed: {name}")
    params = prereg["parameters"]
    if params["pair_sets"]["h10_gated"]["pair_sha256"] != H10_PAIR_SHA256:
        raise RuntimeError("R605 h10 pair set changed")
    if params["pair_sets"]["h20_gated"]["pair_sha256"] != H20_PAIR_SHA256:
        raise RuntimeError("R605 h20 pair set changed")
    if int(params["pair_sets"]["h10_gated"]["pair_count"]) != 31:
        raise RuntimeError("R605 h10 pair count changed")
    if int(params["pair_sets"]["h20_gated"]["pair_count"]) != 45:
        raise RuntimeError("R605 h20 pair count changed")
    return verify_sidecar(PREREG)


def _pairs_by_factor(pairs: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {
        factor_id: [] for factor_id in R578.FACTOR_DIRECTIONS
    }
    for pair in pairs:
        out[str(pair["factor_id"])].append(pair)
    return out


def _build_base_frame(
    root: Path = ROOT,
) -> tuple[pl.DataFrame, pl.DataFrame, dict[str, Any]]:
    """构建 R578 中间框架 + R603 额外 macro state（date-level）。"""
    baseline_pairs = R578.load_confirmed_pairs(root)
    factor_ids = sorted(R578.FACTOR_DIRECTIONS)
    macros = sorted(
        {str(row["macro_id"]) for row in baseline_pairs}
        | {row["macro_id"] for row in H10_PAIRS}
        | {row["macro_id"] for row in H20_PAIRS}
    )
    membership = R578._load_membership(root)
    candidate_panel = R578._load_price_panel(root, membership)
    factor_frame = R578._load_factor_frame(root)
    from app.factor_research.extended_parameter_data import load_existing_market_factors

    macro_frame = load_existing_market_factors(
        root / "data", {macro_id: macro_id for macro_id in macros}
    )
    if macro_frame.height != macro_frame["date"].n_unique():
        raise RuntimeError("R605 macro frame 不是一行/日")

    frame = (
        candidate_panel.select("symbol", "date")
        .join(factor_frame, on=["symbol", "date"], how="left")
        .sort(["date", "symbol"])
    )
    for factor_id in factor_ids:
        count = pl.col(factor_id).is_not_null().sum().over("date")
        rank = pl.col(factor_id).rank(method="average").over("date")
        percentile = ((rank - 1.0) / (count - 1.0).clip(lower_bound=1.0)).clip(0, 1)
        directional = (
            percentile
            if R578.FACTOR_DIRECTIONS[factor_id] == "high"
            else 1.0 - percentile
        )
        frame = frame.with_columns(
            pl.when(pl.col(factor_id).is_not_null() & (count >= R578.MIN_CROSS_SECTION))
            .then(directional)
            .otherwise(None)
            .alias(f"_rank_{factor_id}")
        )

    state_frames = []
    for macro_id in macros:
        state = R576.state_frame(
            macro_frame, macro_id, start=R578.START, train_end=R578.TRAIN_END
        )
        if state.is_empty():
            raise RuntimeError(f"R605 macro state unavailable: {macro_id}")
        state_frames.append(
            state.select("date", pl.col("_high").alias(f"_state_{macro_id}"))
        )
    states = state_frames[0]
    for extra in state_frames[1:]:
        states = states.join(extra, on="date", how="left")
    frame = frame.join(states, on="date", how="left").sort(["date", "symbol"])

    evidence = {
        "rows": int(frame.height),
        "dates": int(frame["date"].n_unique()),
        "date_min": str(frame["date"].min()),
        "date_max": str(frame["date"].max()),
        "baseline_pair_count": len(baseline_pairs),
        "macro_count": len(macros),
        "factor_count": len(factor_ids),
        "macro_ids": macros,
    }
    return frame, candidate_panel, evidence


def _panel_from_pairs(
    frame: pl.DataFrame,
    pairs: list[dict[str, Any]],
    factor_ids: list[str],
) -> pl.DataFrame:
    """按 R578 完全相同逻辑，用给定 pair 集合构建 score 面板。"""
    pair_by_factor = _pairs_by_factor(pairs)
    work = frame
    for factor_id in factor_ids:
        factor_pairs = pair_by_factor[factor_id]
        if not factor_pairs:
            raise RuntimeError(f"R605 factor has no pair: {factor_id}")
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
        denominator = float(len(factor_pairs))
        work = work.with_columns(
            (
                pl.sum_horizontal([vote.fill_null(0.0) for vote in votes])
                / denominator
            ).alias(f"_support_{factor_id}")
        )

    active_cols: list[str] = []
    for factor_id in factor_ids:
        alias = f"_active_{factor_id}"
        work = work.with_columns(
            (pl.col(f"_support_{factor_id}") >= 0.5).cast(pl.Int8).alias(alias)
        )
        active_cols.append(alias)
    work = work.with_columns(
        pl.sum_horizontal([pl.col(alias) for alias in active_cols]).alias("_n_active")
    )
    fallback = pl.col("_n_active") < R578.MIN_ACTIVE_FACTORS
    for factor_id in factor_ids:
        work = work.with_columns(
            pl.when(fallback)
            .then(1)
            .otherwise(pl.col(f"_active_{factor_id}"))
            .alias(f"_weight_{factor_id}")
        )
    numerator = pl.sum_horizontal(
        [
            pl.when(
                (pl.col(f"_weight_{factor_id}") == 1)
                & pl.col(f"_rank_{factor_id}").is_not_null()
            )
            .then(pl.col(f"_rank_{factor_id}"))
            .otherwise(0.0)
            for factor_id in factor_ids
        ]
    )
    denominator = pl.sum_horizontal(
        [
            pl.when(
                (pl.col(f"_weight_{factor_id}") == 1)
                & pl.col(f"_rank_{factor_id}").is_not_null()
            )
            .then(1.0)
            .otherwise(0.0)
            for factor_id in factor_ids
        ]
    )
    core = (
        pl.mean_horizontal([pl.col(f"_rank_{factor_id}") for factor_id in factor_ids])
        * 100.0
    )
    work = work.with_columns(
        (numerator / denominator * 100.0).alias("score"),
        core.alias("core_score"),
        pl.col("_n_active").alias("active_factor_count"),
    )
    return work.select(
        "symbol", "date", "score", "core_score", "active_factor_count"
    ).sort(["date", "symbol"])


def _max_abs_diff(joined: pl.DataFrame, left: str, right: str) -> float:
    value = joined.select(
        pl.when(
            pl.col(left).fill_nan(None).is_null()
            & pl.col(right).fill_nan(None).is_null()
        )
        .then(0.0)
        .when(
            pl.col(left).fill_nan(None).is_null()
            | pl.col(right).fill_nan(None).is_null()
        )
        .then(float("inf"))
        .otherwise(
            (pl.col(left).fill_nan(None) - pl.col(right).fill_nan(None)).abs()
        )
        .max()
    ).item()
    return float(value or 0.0)


def _panel_diff_summary(
    variant: pl.DataFrame, baseline: pl.DataFrame
) -> dict[str, Any]:
    joined = variant.select(
        "symbol",
        "date",
        pl.col("score").alias("v_score"),
        pl.col("active_factor_count").alias("v_active"),
    ).join(
        baseline.select(
            "symbol",
            "date",
            pl.col("score").alias("b_score"),
            pl.col("active_factor_count").alias("b_active"),
        ),
        on=["symbol", "date"],
        how="inner",
    )
    if joined.height != variant.height or joined.height != baseline.height:
        raise RuntimeError("R605 score diff key set mismatch")
    v_null_expr = pl.col("v_score").fill_nan(None).is_null()
    b_null_expr = pl.col("b_score").fill_nan(None).is_null()
    mismatch = joined.filter(v_null_expr ^ b_null_expr).height
    finite = joined.filter(~v_null_expr & ~b_null_expr)
    diff = (finite["v_score"] - finite["b_score"]).abs()
    changed_finite = int((diff > 1e-10).sum())
    changed_rows = changed_finite + mismatch
    active_changed = int((joined["v_active"] != joined["b_active"]).sum())
    return {
        "rows": int(joined.height),
        "null_mismatch_rows": int(mismatch),
        "changed_rows": int(changed_rows),
        "changed_ratio": round(float(changed_rows) / float(joined.height), 8),
        "changed_finite_rows": int(changed_finite),
        "mean_abs_score_diff": round(float(diff.mean()), 8) if diff.len() else None,
        "max_abs_score_diff": round(float(diff.max()), 8) if diff.len() else None,
        "active_factor_count_changed_rows": active_changed,
        "active_factor_count_changed_ratio": round(
            float(active_changed) / float(joined.height), 8
        ),
    }


def _build_score_panels(
    root: Path, frame: pl.DataFrame
) -> tuple[dict[str, pl.DataFrame], dict[str, Any]]:
    factor_ids = sorted(R578.FACTOR_DIRECTIONS)
    baseline_pairs = R578.load_confirmed_pairs(root)
    r578_panel, _candidate_panel, r578_coverage = R578.build_score_panel(root)
    baseline_rebuild = _panel_from_pairs(frame, baseline_pairs, factor_ids)
    if baseline_rebuild.height != r578_panel.height:
        raise RuntimeError("R605 baseline rebuild row count differs from R578")
    joined = baseline_rebuild.join(
        r578_panel.select(
            "symbol",
            "date",
            pl.col("score").alias("_r578_score"),
            pl.col("core_score").alias("_r578_core"),
            pl.col("active_factor_count").alias("_r578_active"),
        ),
        on=["symbol", "date"],
        how="inner",
    )
    if joined.height != r578_panel.height:
        raise RuntimeError("R605 baseline rebuild key set differs from R578")
    score_diff = _max_abs_diff(joined, "score", "_r578_score")
    core_diff = _max_abs_diff(joined, "core_score", "_r578_core")
    active_diff = _max_abs_diff(joined, "active_factor_count", "_r578_active")
    if score_diff > 1e-10 or core_diff > 1e-10 or active_diff != 0.0:
        raise RuntimeError(
            "R605 h5 baseline differs from R578.build_score_panel: "
            f"score={score_diff}, core={core_diff}, active={active_diff}"
        )

    r578_result = json.loads(R578_RESULT.read_text(encoding="utf-8"))
    published_coverage = (r578_result.get("metrics") or {}).get("coverage") or {}
    observed_coverage = {
        "rows": int(r578_panel.height),
        "score_non_null": int(r578_panel["score"].drop_nulls().len()),
        "core_non_null": int(r578_panel["core_score"].drop_nulls().len()),
        "date_min": str(r578_panel["date"].min()),
        "date_max": str(r578_panel["date"].max()),
        "active_factor_mean": round(float(r578_panel["active_factor_count"].mean()), 4),
        "active_factor_min": int(r578_panel["active_factor_count"].min()),
        "active_factor_max": int(r578_panel["active_factor_count"].max()),
    }
    coverage_mismatch = {
        key: {"published": published_coverage.get(key), "observed": value}
        for key, value in observed_coverage.items()
        if published_coverage.get(key) != value
    }
    if coverage_mismatch:
        raise RuntimeError(f"R605 baseline coverage differs from R578: {coverage_mismatch}")

    panels = {
        "h5_baseline": r578_panel,
        "h10_gated": _panel_from_pairs(frame, H10_PAIRS, factor_ids),
        "h20_gated": _panel_from_pairs(frame, H20_PAIRS, factor_ids),
    }
    for variant, panel in panels.items():
        if panel["score"].drop_nulls().len() == 0:
            raise RuntimeError(f"R605 variant score empty: {variant}")

    coverage = {
        "rows": int(r578_panel.height),
        "r578_coverage": r578_coverage,
        "r578_published_coverage": published_coverage,
        "r578_published_coverage_match": True,
        "baseline_rebuild_score_max_abs_diff": score_diff,
        "baseline_rebuild_core_max_abs_diff": core_diff,
        "baseline_rebuild_active_max_abs_diff": active_diff,
        "score_difference_vs_baseline": {
            "h10_gated": _panel_diff_summary(panels["h10_gated"], panels["h5_baseline"]),
            "h20_gated": _panel_diff_summary(panels["h20_gated"], panels["h5_baseline"]),
        },
        "variants": {
            variant: {
                "score_non_null": int(panel["score"].drop_nulls().len()),
                "score_nan": int(panel["score"].is_nan().sum()),
                "core_non_null": int(panel["core_score"].drop_nulls().len()),
                "active_factor_mean": round(
                    float(panel["active_factor_count"].mean()), 4
                ),
                "active_factor_min": int(panel["active_factor_count"].min()),
                "active_factor_max": int(panel["active_factor_count"].max()),
            }
            for variant, panel in panels.items()
        },
    }
    return panels, coverage


def _run_grid(
    runtime: dict[str, Any], service: Any, panels: dict[str, pl.DataFrame]
) -> dict[tuple[str, str, str], dict[str, Any]]:
    runs: dict[tuple[str, str, str], dict[str, Any]] = {}
    for variant in VARIANT_IDS:
        for window, (start, end) in WINDOWS.items():
            print(
                f"R605 prepare {variant} {window} {start}..{end}",
                file=sys.stderr,
                flush=True,
            )
            prepared = R578._prepare(runtime, service, panels[variant], start, end)
            for cost in COSTS:
                label = f"r605_{variant}_{window}_{cost}"
                print(f"R605 run {label}", file=sys.stderr, flush=True)
                runs[(variant, window, cost)] = R578._run_window(
                    runtime,
                    service,
                    prepared,
                    score_field="score",
                    sizing="equal",
                    start=start,
                    end=end,
                    cost_label=cost,
                    label=label,
                )
    return runs


def _curve_corr(
    run_a: dict[str, Any], run_b: dict[str, Any], start: date, end: date
) -> float | None:
    a = R554._curve_returns(run_a["curve"])
    b = R554._curve_returns(run_b["curve"])
    common = sorted(
        day for day in set(a) & set(b) if start <= date.fromisoformat(day) <= end
    )
    if len(common) < 3:
        return None
    av = [a[day] for day in common]
    bv = [b[day] for day in common]
    if statistics.pstdev(av) <= 0 or statistics.pstdev(bv) <= 0:
        return None
    return round(float(statistics.correlation(av, bv)), 8)


def _one_sided_increment_stats(values: list[float]) -> dict[str, Any]:
    if len(values) <= NW_LAG + 2:
        return {
            "n_dates": len(values),
            "mean_daily_delta": None,
            "nw_t": None,
            "p_one_sided_positive": None,
        }
    nw = stats_v2.newey_west_t(values, lag=NW_LAG)
    if nw is None:
        return {
            "n_dates": len(values),
            "mean_daily_delta": None,
            "nw_t": None,
            "p_one_sided_positive": None,
        }
    t_stat = float(nw[0])
    p_value = 1.0 - statistics.NormalDist().cdf(t_stat)
    return {
        "n_dates": len(values),
        "mean_daily_delta": round(float(nw[1]), 10),
        "nw_t": round(t_stat, 8),
        "p_one_sided_positive": round(float(p_value), 10),
    }


def _build_increments(
    runs: dict[tuple[str, str, str], dict[str, Any]]
) -> dict[str, Any]:
    result: dict[str, Any] = {variant: {} for variant in ENHANCEMENT_VARIANTS}
    for variant in ENHANCEMENT_VARIANTS:
        for window in WINDOWS:
            result[variant][window] = {}
            for cost in COSTS:
                values = R584._paired_daily_delta(
                    runs[(variant, window, cost)],
                    runs[("h5_baseline", window, cost)],
                )
                result[variant][window][cost] = _one_sided_increment_stats(values)
    # BH family = 3: baseline p=1 + two enhancement p-values.
    for window in WINDOWS:
        for cost in COSTS:
            pvals = [1.0] + [
                result[variant][window][cost]["p_one_sided_positive"]
                if result[variant][window][cost]["p_one_sided_positive"] is not None
                else 1.0
                for variant in ENHANCEMENT_VARIANTS
            ]
            qvals = stats_v2.bh_fdr_qvalues(pvals)
            for index, variant in enumerate(ENHANCEMENT_VARIANTS, start=1):
                result[variant][window][cost]["bh_fdr_q"] = (
                    round(float(qvals[index]), 10) if qvals[index] is not None else None
                )
    return result


def _formal_evidence_summary(variant_metrics: dict[str, Any]) -> dict[str, Any]:
    runs: dict[str, dict[str, Any]] = {}
    all_complete = True
    for window in WINDOWS:
        for cost in COSTS:
            evidence = variant_metrics[window][cost].get("execution_evidence") or {}
            complete = (
                evidence.get("persistence") == "saved"
                and evidence.get("lookahead") == "passed"
                and evidence.get("execution_timing") == "passed"
            )
            runs[f"{window}_{cost}"] = {
                "run_id": evidence.get("run_id"),
                "persistence": evidence.get("persistence"),
                "lookahead": evidence.get("lookahead"),
                "execution_timing": evidence.get("execution_timing"),
                "manifest_path": evidence.get("manifest_path"),
                "manifest_sha256": evidence.get("manifest_sha256"),
                "complete": complete,
            }
            all_complete = all_complete and complete
    return {
        "all_six_runs_complete": all_complete,
        "run_count": len(runs),
        "runs": runs,
    }


def _variant_gate(
    variant: str,
    *,
    variant_metrics: dict[str, Any],
    baseline_metrics: dict[str, Any],
    increments: dict[str, Any],
    correlation: float | None,
    formal_evidence: dict[str, Any],
) -> dict[str, Any]:
    train = variant_metrics["train"]["2x"]
    baseline_train = baseline_metrics["train"]["2x"]
    validation = variant_metrics["validation"]["2x"]
    recent = variant_metrics["recent"]["2x"]
    inc = increments[variant]["train"]["2x"]
    train_delta = float(train["annual_excess_hs300"]) - float(
        baseline_train["annual_excess_hs300"]
    )
    max_avg_exposure = max(
        float(variant_metrics[window][cost].get("avg_exposure") or 0.0)
        for window in WINDOWS
        for cost in COSTS
    )
    checks = {
        "train_excess_hs300_delta_positive": train_delta > 0.0,
        "train_nw_p_le_0_20": inc.get("p_one_sided_positive") is not None
        and float(inc["p_one_sided_positive"]) <= MAX_INCREMENTAL_P,
        "train_bh_fdr_q_le_0_20": inc.get("bh_fdr_q") is not None
        and float(inc["bh_fdr_q"]) <= MAX_FDR_Q,
        "baseline_corr_le_0_95": correlation is not None
        and float(correlation) <= MAX_BASELINE_CORR,
        "validation_excess_hs300_annual_gt_minus_0_05": float(
            validation["annual_excess_hs300"]
        )
        > VALIDATION_NOISE_FLOOR,
        "recent_excess_hs300_annual_positive": float(
            recent["annual_excess_hs300"]
        )
        > 0.0,
        "max_exposure_le_1": max_avg_exposure <= MAX_EXPOSURE,
        "formal_evidence_all_passed": formal_evidence.get("all_six_runs_complete")
        is True,
    }
    return {
        "variant_id": variant,
        "checks": checks,
        "candidate_pass": all(checks.values()),
        "status": "candidate_pass" if all(checks.values()) else "reject",
        "train_excess_hs300_annual": round(
            float(train["annual_excess_hs300"]), 10
        ),
        "baseline_train_excess_hs300_annual": round(
            float(baseline_train["annual_excess_hs300"]), 10
        ),
        "train_excess_hs300_delta": round(train_delta, 10),
        "train_incremental_p": inc.get("p_one_sided_positive"),
        "train_incremental_q": inc.get("bh_fdr_q"),
        "train_baseline_corr": correlation,
        "validation_excess_hs300_annual": round(
            float(validation["annual_excess_hs300"]), 10
        ),
        "recent_excess_hs300_annual": round(
            float(recent["annual_excess_hs300"]), 10
        ),
        "max_avg_exposure": round(max_avg_exposure, 10),
        "formal_evidence": formal_evidence,
    }


def run_study(root: Path = ROOT) -> dict[str, Any]:
    _verify_binding(root)
    frame, candidate_panel, frame_evidence = _build_base_frame(root)
    panels, score_coverage = _build_score_panels(root, frame)

    runtime = R542.load_runtime(root)
    service = runtime["p5"].portfolio._service()
    hs300 = R554._load_hs300_returns(service)
    equal_weight = R554._load_equal_weight_returns(candidate_panel)
    runs = _run_grid(runtime, service, panels)

    variant_metrics: dict[str, Any] = {variant: {} for variant in VARIANT_IDS}
    for variant in VARIANT_IDS:
        for window in WINDOWS:
            variant_metrics[variant][window] = {}
            for cost in COSTS:
                variant_metrics[variant][window][cost] = R584._run_metrics(
                    runs[(variant, window, cost)],
                    hs300=hs300,
                    equal_weight=equal_weight,
                    label=f"r605_{variant}_{window}_{cost}",
                )

    increments = _build_increments(runs)
    correlations = {
        variant: _curve_corr(
            runs[(variant, "train", "2x")],
            runs[("h5_baseline", "train", "2x")],
            START,
            TRAIN_END,
        )
        for variant in ENHANCEMENT_VARIANTS
    }
    formal_by_variant = {
        variant: _formal_evidence_summary(variant_metrics[variant])
        for variant in VARIANT_IDS
    }

    gates: dict[str, Any] = {}
    gates["h5_baseline"] = {
        "variant_id": "h5_baseline",
        "status": "baseline",
        "candidate_pass": False,
        "train_excess_hs300_annual": round(
            float(variant_metrics["h5_baseline"]["train"]["2x"]["annual_excess_hs300"]), 10
        ),
        "train_incremental_p": 1.0,
        "train_incremental_q": None,
        "train_baseline_corr": 1.0,
        "validation_excess_hs300_annual": round(
            float(
                variant_metrics["h5_baseline"]["validation"]["2x"][
                    "annual_excess_hs300"
                ]
            ),
            10,
        ),
        "recent_excess_hs300_annual": round(
            float(
                variant_metrics["h5_baseline"]["recent"]["2x"][
                    "annual_excess_hs300"
                ]
            ),
            10,
        ),
        "max_avg_exposure": round(
            max(
                float(variant_metrics["h5_baseline"][window][cost].get("avg_exposure") or 0.0)
                for window in WINDOWS
                for cost in COSTS
            ),
            10,
        ),
    }
    for variant in ENHANCEMENT_VARIANTS:
        gates[variant] = _variant_gate(
            variant,
            variant_metrics=variant_metrics[variant],
            baseline_metrics=variant_metrics["h5_baseline"],
            increments=increments,
            correlation=correlations[variant],
            formal_evidence=formal_by_variant[variant],
        )

    passing = [
        variant for variant in ENHANCEMENT_VARIANTS if gates[variant]["candidate_pass"]
    ]
    admitted_count = len(passing)
    rejected_count = len(ENHANCEMENT_VARIANTS) - admitted_count
    research_gate_conclusion = (
        "admitted_for_research" if admitted_count else "rejected"
    )
    contract_conclusion = "diagnostic_only" if admitted_count else "rejected"

    receipt = build_standard_validation_receipt(
        {
            "status": "not_applicable",
            "reason": "诊断持有期组合变体不产生 GBM 标准验证声明。",
        },
        {
            "status": "not_applicable",
            "reason": "pair 集合来自 R603 预注册 finalist，本轮无参数搜索。",
        },
        artifacts=[],
    )
    checked = check_standard_validation_constraints(
        receipt, research_type=RESEARCH_TYPE
    )
    if not checked["pass"]:
        raise RuntimeError(f"R605 standard validation failed: {checked['errors']}")

    deltas_vs_baseline = {
        variant: {
            window: {
                cost: R584._delta_metrics(
                    variant_metrics[variant][window][cost],
                    variant_metrics["h5_baseline"][window][cost],
                )
                for cost in COSTS
            }
            for window in WINDOWS
        }
        for variant in ENHANCEMENT_VARIANTS
    }

    negative_knowledge: list[str] = [
        "R605 is a diagnostic_simulation; R578's admitted_for_research status is unchanged.",
        "R603 finalists come from the same underlying price path as R578/R577A h5 pairs; this is not independent OOS evidence.",
    ]
    for variant in ENHANCEMENT_VARIANTS:
        if gates[variant]["candidate_pass"]:
            negative_knowledge.append(f"{variant} passed all pre-registered gates.")
        else:
            failed = gates[variant]["checks"]
            negative_knowledge.append(
                f"{variant} failed gate(s): "
                + ", ".join(name for name, passed in failed.items() if not passed)
            )

    known_limits = [
        *scientific_design()["gates"]["known_limits"],
        "R578 baseline score is reproduced from R578.build_score_panel and checked against the published coverage profile; no published score vector is available in the R578 result JSON.",
        "The h10/h20 variants are not independent replications; they use the same R578 price/factor panel and overlapping forward-return labels.",
        "Recent is a pre-registered robustness gate only; it is not used to select pairs, weights, or execution parameters.",
    ]

    payload: dict[str, Any] = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "design": scientific_design(),
        "inputs": {
            "panel": frame_evidence,
            "score_coverage": score_coverage,
            "pair_set_counts": {
                "h10_gated": len(H10_PAIRS),
                "h20_gated": len(H20_PAIRS),
            },
            "pair_set_hashes": {
                "h10_gated": H10_PAIR_SHA256,
                "h20_gated": H20_PAIR_SHA256,
            },
        },
        "baseline_windows": variant_metrics["h5_baseline"],
        "variants": {
            variant: variant_metrics[variant] for variant in ENHANCEMENT_VARIANTS
        },
        "deltas_vs_baseline": deltas_vs_baseline,
        "increment_tests": increments,
        "variant_correlations": correlations,
        "gates": gates,
        "passing_variants": passing,
        "admitted_count": admitted_count,
        "rejected_count": rejected_count,
        "contract_conclusion": contract_conclusion,
        "research_gate_conclusion": research_gate_conclusion,
        "standard_validation": receipt,
        "known_limits": known_limits,
        "negative_knowledge": negative_knowledge,
        "output_policy": scientific_design()["output_policy"],
    }
    return payload


def render_markdown(payload: dict[str, Any]) -> str:
    lines = [
        "# R605 信号持有期（signal horizon）组合变体",
        "",
        "> research_type=`diagnostic_simulation`；诊断组合模拟，不是 project_formal。",
        "> h5_baseline = R578 原 score；h10/h20 = R603 finalist pair 重建 gating score。",
        "> recent 仅作预注册稳健性 gate，不参与 pair 集选择或权重拟合。",
        "",
        "## 结论",
        "",
        f"- 合同结论：`{payload['contract_conclusion']}`",
        f"- research gate：`{payload['research_gate_conclusion']}`",
        f"- passing variants：{payload['passing_variants'] if payload['passing_variants'] else '无'}",
        f"- admitted：{payload['admitted_count']}；rejected：{payload['rejected_count']}",
        f"- h10 pair：{payload['inputs']['pair_set_counts']['h10_gated']}；"
        f"h20 pair：{payload['inputs']['pair_set_counts']['h20_gated']}",
        "",
        "## 三 variant 窗口超额（2x，年化 relative HS300）",
        "",
        "| variant | train excess | validation excess | recent excess | train delta vs h5 | train NW p | BH q | corr to h5 | gate |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    baseline = payload["gates"]["h5_baseline"]
    lines.append(
        f"| `h5_baseline` | {baseline['train_excess_hs300_annual']:+.6f} | "
        f"{baseline['validation_excess_hs300_annual']:+.6f} | "
        f"{baseline['recent_excess_hs300_annual']:+.6f} | — | — | — | — | baseline |"
    )
    for variant in ENHANCEMENT_VARIANTS:
        gate = payload["gates"][variant]
        lines.append(
            f"| `{variant}` | {gate['train_excess_hs300_annual']:+.6f} | "
            f"{gate['validation_excess_hs300_annual']:+.6f} | "
            f"{gate['recent_excess_hs300_annual']:+.6f} | "
            f"{gate['train_excess_hs300_delta']:+.6f} | "
            f"{gate['train_incremental_p'] if gate['train_incremental_p'] is not None else '—'} | "
            f"{gate['train_incremental_q'] if gate['train_incremental_q'] is not None else '—'} | "
            f"{gate['train_baseline_corr'] if gate['train_baseline_corr'] is not None else '—'} | "
            f"{'PASS' if gate['candidate_pass'] else 'reject'} |"
        )
    lines += ["", "## Gate 明细", ""]
    for variant in ENHANCEMENT_VARIANTS:
        gate = payload["gates"][variant]
        lines.append(f"### `{variant}`")
        lines.append("")
        for name, passed in gate["checks"].items():
            lines.append(f"- {name}: {'通过' if passed else '未过'}")
        lines.append("")
    lines += [
        "## Score 与 baseline 的差异",
        "",
        "| variant | changed rows | changed ratio | mean abs diff | max abs diff | active count changed ratio |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for variant in ENHANCEMENT_VARIANTS:
        diff = payload["inputs"]["score_coverage"]["score_difference_vs_baseline"][variant]
        lines.append(
            f"| `{variant}` | {diff['changed_rows']} / {diff['rows']} | "
            f"{diff['changed_ratio']:.4%} | {diff['mean_abs_score_diff']} | "
            f"{diff['max_abs_score_diff']} | {diff['active_factor_count_changed_ratio']:.4%} |"
        )
    lines += [
        "",
        "## Pair 集与 baseline 校验",
        "",
        f"- h5 baseline 重建 score max abs diff：{payload['inputs']['score_coverage']['baseline_rebuild_score_max_abs_diff']}",
        f"- h5 baseline 与 R578 published coverage 一致：{payload['inputs']['score_coverage']['r578_published_coverage_match']}",
        f"- h10 pair sha256：`{payload['inputs']['pair_set_hashes']['h10_gated']}`",
        f"- h20 pair sha256：`{payload['inputs']['pair_set_hashes']['h20_gated']}`",
        "",
        "## 边界",
        "",
        *[f"- {item}" for item in payload["known_limits"]],
        "",
    ]
    return "\n".join(lines)


def publish_result(payload: dict[str, Any]) -> dict[str, Any]:
    prereg_hash = verify_sidecar(PREREG)
    result = ResearchResultEnvelope.model_validate(
        {
            "schema_version": 1,
            "research_id": RESEARCH_ID,
            "research_type": RESEARCH_TYPE,
            "runner": RUNNER,
            "runner_sha256": sha256(Path(__file__).resolve()),
            "preregistration_sha256": prereg_hash,
            "generated_at": payload["generated_at"],
            "conclusion": payload["contract_conclusion"],
            "gate_results": {
                "variant_count": len(VARIANT_IDS),
                "enhancement_variant_count": len(ENHANCEMENT_VARIANTS),
                "admitted_count": payload["admitted_count"],
                "rejected_count": payload["rejected_count"],
                "passing_variants": payload["passing_variants"],
                "gates": payload["gates"],
                "contract_conclusion": payload["contract_conclusion"],
                "research_gate_conclusion": payload["research_gate_conclusion"],
                "pair_set_counts": payload["inputs"]["pair_set_counts"],
                "pair_set_hashes": payload["inputs"]["pair_set_hashes"],
                "selection_uses_recent": False,
                "recent_use": "pre_registered_robustness_gate_only_not_used_for_pair_selection_or_parameter_tuning",
            },
            "metrics": {
                "design": payload["design"],
                "inputs": payload["inputs"],
                "baseline_windows": payload["baseline_windows"],
                "variants": payload["variants"],
                "deltas_vs_baseline": payload["deltas_vs_baseline"],
                "increment_tests": payload["increment_tests"],
                "variant_correlations": payload["variant_correlations"],
                "gates": payload["gates"],
                "passing_variants": payload["passing_variants"],
                "standard_validation": payload["standard_validation"],
                "known_limits": payload["known_limits"],
                "output_policy": payload["output_policy"],
            },
            "source_result_hashes": [
                sha256(R578_RESULT),
                sha256(R603_RESULT),
                sha256(R577A_RESULT),
                _tree_hash(V3_TIMESERIES),
            ],
            "formal_evidence": None,
            "known_limits": payload["known_limits"],
            "negative_knowledge": payload["negative_knowledge"],
            "output_policy": payload["output_policy"],
        }
    )
    published = publish_research_artifacts(
        DATA,
        preregistration_path=PREREG,
        result=result,
        markdown=render_markdown(payload),
        operation="r605_signal_horizon_portfolio_published",
    )
    return published.__dict__


def _score_check(root: Path = ROOT) -> dict[str, Any]:
    """冻结前结构检查：只验证 score 构造，不运行组合收益。"""
    frame, _candidate_panel, frame_evidence = _build_base_frame(root)
    panels, coverage = _build_score_panels(root, frame)
    return {
        "research_id": RESEARCH_ID,
        "frame": frame_evidence,
        "pair_set_counts": {
            "h10_gated": len(H10_PAIRS),
            "h20_gated": len(H20_PAIRS),
        },
        "pair_set_hashes": {
            "h10_gated": H10_PAIR_SHA256,
            "h20_gated": H20_PAIR_SHA256,
        },
        "coverage": coverage,
        "variant_shapes": {
            variant: {
                "rows": int(panel.height),
                "dates": int(panel["date"].n_unique()),
                "score_nan": int(panel["score"].is_nan().sum()),
            }
            for variant, panel in panels.items()
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument("--score-check", action="store_true")
    args = parser.parse_args()

    if args.freeze_preregistration:
        path = freeze_preregistration(ROOT)
        print(
            json.dumps(
                {
                    "preregistration": str(path.relative_to(ROOT)),
                    "preregistration_sha256": verify_sidecar(path),
                },
                ensure_ascii=False,
            )
        )
        return 0

    if args.preflight:
        design = scientific_design()
        design["preregistration_sha256"] = verify_sidecar(PREREG)
        print(json.dumps(design, ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    if args.score_check:
        print(
            json.dumps(
                _score_check(ROOT),
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
                default=str,
            )
        )
        return 0

    if RESULT.exists() or MARKDOWN.exists():
        raise FileExistsError("R605 result already exists")
    payload = run_study(ROOT)
    published = publish_result(payload)
    print(
        json.dumps(
            {
                "research_id": RESEARCH_ID,
                "preregistration_sha256": verify_sidecar(PREREG),
                "result_sha256": published["result_sha256"],
                "ledger_record_id": published["ledger_record_id"],
                "contract_conclusion": payload["contract_conclusion"],
                "research_gate_conclusion": payload["research_gate_conclusion"],
                "passing_variants": payload["passing_variants"],
                "admitted_count": payload["admitted_count"],
                "rejected_count": payload["rejected_count"],
                "pair_set_counts": payload["inputs"]["pair_set_counts"],
                "pair_set_hashes": payload["inputs"]["pair_set_hashes"],
                "score_difference_vs_baseline": payload["inputs"]["score_coverage"][
                    "score_difference_vs_baseline"
                ],
                "gates": {
                    variant: {
                        "candidate_pass": payload["gates"][variant]["candidate_pass"],
                        "train_excess_hs300_delta": payload["gates"][variant][
                            "train_excess_hs300_delta"
                        ],
                        "train_incremental_p": payload["gates"][variant][
                            "train_incremental_p"
                        ],
                        "train_incremental_q": payload["gates"][variant][
                            "train_incremental_q"
                        ],
                        "train_baseline_corr": payload["gates"][variant][
                            "train_baseline_corr"
                        ],
                    }
                    for variant in ENHANCEMENT_VARIANTS
                },
            },
            ensure_ascii=False,
            indent=2,
            default=str,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
