#!/usr/bin/env python3
"""R687: read-only fold-path attribution across 11 frozen factor increments."""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import sys
from collections.abc import Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))
RESEARCH_ID = "R687"
RESEARCH_TYPE = "derived_analysis_only"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r687_fold_path_attribution_preregistration.json"
)
PREREG = RESEARCH_PREREGISTRATION
RUNNER = "scripts/research_r687_fold_path_attribution.py"
TEST = "backend/tests/test_research_r687_fold_path_attribution.py"
PLAN = "docs/superpowers/plans/2026-12-14-r687-fold-path-attribution.md"
SPEC = "docs/superpowers/specs/2026-12-14-r687-fold-path-attribution.md"
RESEARCH_DIR = Path("data/factor_research/research")
SOURCE_RESULTS = {
    "R675A": "r675a_vwap_bias_recovery_result.json",
    "R676V5": "r676_vol_price_corr_residual_v5_result.json",
    "R677A": "r677a_turnover_z_result.json",
    "R678": "r678_analyst_rating_result.json",
    "R679": "r679_cash_flow_stability_result.json",
    "R680": "r680_momentum_20d_result.json",
    "R681": "r681_net_debt_improvement_result.json",
    "R682": "r682_log_amount_result.json",
    "R683": "r683_accrual_result.json",
    "R684": "r684_ocf_ni_result.json",
    "R685": "r685_dividend_ttm_cash_result.json",
}
SOURCE_IDS = tuple(SOURCE_RESULTS)
CONTROL_RESULT = "r673a_runtime_score_weight_recovery_result.json"
AMENDMENT = "r683_result_label_amendment_2026-12-13.json"
FOLD_YEARS = (("f1", "2022"), ("f2", "2023"), ("f3", "2024"))
RUN_KEYS = frozenset(
    (w, c)
    for w, cs in {
        "f1": ("2x",),
        "f2": ("2x",),
        "f3": ("2x",),
        "train": ("2x", "3x"),
        "validation": ("2x", "3x"),
        "recent": ("2x", "3x"),
        "full": ("2x", "3x", "5x"),
    }.items()
    for c in cs
)
OUTPUT_POLICY = {
    "active_version": None,
    "orders_generated": False,
    "paper_target_generated": False,
    "production_enabled": False,
}


def output_policy() -> dict[str, Any]:
    return dict(OUTPUT_POLICY)


def _sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _sidecar(path: Path) -> str:
    path, side = Path(path), Path(path).with_name(Path(path).name + ".sha256")
    if not path.is_file() or not side.is_file():
        raise FileNotFoundError(f"missing frozen artifact or sidecar: {path}")
    parts = side.read_text(encoding="ascii").strip().split()
    if len(parts) != 2 or parts[1] != path.name or parts[0] != _sha(path):
        raise RuntimeError(f"sidecar mismatch: {path.name}")
    return parts[0]


def _load(path: Path) -> dict[str, Any]:
    _sidecar(path)
    value = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise RuntimeError(f"expected JSON object: {path.name}")
    return value


def _obj(value: Any, label: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise RuntimeError(f"{label} must be an object")
    return value


def _num(value: Any, label: str) -> float:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(float(value))
    ):
        raise RuntimeError(f"{label} must be a finite number")
    return float(value)


def _int(value: Any, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise RuntimeError(f"{label} must be a nonnegative integer")
    return value


def _delta_pp(left: Any, right: Any, label: str) -> float:
    return round((_num(left, label) - _num(right, label)) * 100.0, 8)


def identity_hash_keys() -> tuple[str, ...]:
    return (
        *tuple(f"source_{rid.lower()}_result_sha256" for rid in SOURCE_IDS),
        "r673a_result_sha256",
        "r683_amendment_sha256",
        "r687_runner_sha256",
        "r687_test_sha256",
        "r687_plan_sha256",
        "r687_spec_sha256",
    )


def source_identity_hashes(root: Path) -> dict[str, str]:
    values = {
        f"source_{rid.lower()}_result_sha256": _sidecar(root / RESEARCH_DIR / name)
        for rid, name in SOURCE_RESULTS.items()
    }
    values.update(
        {
            "r673a_result_sha256": _sidecar(root / RESEARCH_DIR / CONTROL_RESULT),
            "r683_amendment_sha256": _sidecar(root / RESEARCH_DIR / AMENDMENT),
            "r687_runner_sha256": _sha(Path(__file__).resolve()),
            "r687_test_sha256": _sha(root / TEST),
            "r687_plan_sha256": _sha(root / PLAN),
            "r687_spec_sha256": _sha(root / SPEC),
        }
    )
    if set(values) != set(identity_hash_keys()):
        raise RuntimeError("R687 identity key set changed")
    return {key: values[key] for key in identity_hash_keys()}


def _candidate_runs(
    source: Mapping[str, Any], control: str
) -> tuple[str, dict[tuple[str, str, str], Mapping[str, Any]]]:
    metrics = _obj(source.get("metrics"), f"{source.get('research_id')} metrics")
    candidate = _obj(
        _obj(metrics.get("selection"), "selection").get("points")[0], "selection.points[0]"
    ).get("variant")
    if not isinstance(candidate, str) or not candidate or candidate == control:
        raise RuntimeError("candidate/control variant mismatch")
    rows = metrics.get("runs")
    if not isinstance(rows, list):
        raise RuntimeError("metrics.runs must be a list")
    lookup = {}
    for row in rows:
        row = _obj(row, "run")
        key = (str(row.get("variant")), str(row.get("window")), str(row.get("cost")))
        if key in lookup:
            raise RuntimeError(f"duplicate run key: {key}")
        lookup[key] = row
    expected = {(v, w, c) for v in (candidate, control) for w, c in RUN_KEYS}
    if set(lookup) != expected:
        raise RuntimeError(
            "run matrix does not exactly match the candidate/control variant universe"
        )
    return candidate, lookup


def _yearly(run: Mapping[str, Any], years: Sequence[str], label: str) -> dict[str, float]:
    rows = _obj(_obj(run.get("metrics"), label).get("comparison"), label).get("yearly")
    if not isinstance(rows, list):
        raise RuntimeError(f"{label} yearly rows missing")
    out = {}
    for row in rows:
        row = _obj(row, f"{label} yearly row")
        year = str(row.get("year"))
        if year in out:
            raise RuntimeError(f"{label} duplicate year: {year}")
        out[year] = _num(row.get("strategy_return"), f"{label} yearly.strategy_return")
    if set(out) != set(years):
        raise RuntimeError(f"{label} yearly years changed")
    return out


def _selection_info(source: Mapping[str, Any], candidate: str) -> dict[str, Any]:
    metrics = _obj(source["metrics"], "metrics")
    selection = _obj(metrics.get("selection"), "selection")
    point = _obj(selection["points"][0], "selection.points[0]")
    selected_variant = selection.get("selected_variant")
    if (
        selected_variant not in (None, candidate)
        or point.get("selected") != (selected_variant == candidate)
        or point.get("selection_eligible") != (selected_variant == candidate)
    ):
        raise RuntimeError("published selection flags changed")
    if (
        selection.get("selection_uses_validation") is True
        or selection.get("selection_uses_recent") is True
    ):
        raise RuntimeError("validation/recent used for selection")
    first = _obj(selection.get("validation_confirmation"), "selection.validation_confirmation")
    second = _obj(metrics.get("validation_confirmation"), "metrics.validation_confirmation")
    if first != second or first.get("reselect_performed") is True:
        raise RuntimeError("validation confirmation changed or reselected")
    mean, compounded = (
        _num(point.get("mean_incremental_excess_annual"), "mean_incremental_excess_annual"),
        _num(point.get("compounded_incremental_return"), "compounded_incremental_return"),
    )
    return {
        "selected_variant": selected_variant,
        "selected": point.get("selected"),
        "selection_eligible": point.get("selection_eligible"),
        "mean_incremental_excess_annual": mean,
        "mean_incremental_excess_annual_pp": round(mean * 100.0, 8),
        "compounded_incremental_return": compounded,
        "compounded_incremental_return_pp": round(compounded * 100.0, 8),
        "min_incremental_sharpe": point.get("min_incremental_sharpe"),
        "validation_confirmation": copy.deepcopy(dict(first)),
    }


def _risk(profiles: Mapping[str, Any], variant: str) -> dict[str, Any]:
    profile = _obj(
        _obj(_obj(profiles.get(variant), variant).get("full"), "full").get("2x"), "full 2x"
    )
    return {
        "annualized_return": _num(profile.get("annualized_return"), "annualized_return"),
        "max_drawdown": _num(profile.get("max_drawdown"), "max_drawdown"),
        "avg_win_loss_ratio": _num(profile.get("avg_win_loss_ratio"), "avg_win_loss_ratio"),
        "profit_factor": _num(profile.get("profit_factor"), "profit_factor"),
        "trade_count": _int(profile.get("trade_count"), "profile trade_count"),
    }


def _control_reference(
    control_result: Mapping[str, Any], control: str
) -> dict[tuple[str, str], Mapping[str, Any]]:
    if control_result.get("research_id") != "R673A":
        raise RuntimeError("R673A control identity changed")
    rows = _obj(control_result.get("metrics"), "control metrics").get("runs")
    if not isinstance(rows, list):
        raise RuntimeError("R673A control runs missing")
    matching = [
        _obj(row, "control run")
        for row in rows
        if _obj(row, "control run").get("variant") == control
    ]
    lookup = {(str(row.get("window")), str(row.get("cost"))): row for row in matching}
    if len(matching) != 12 or len(lookup) != 12 or set(lookup) != RUN_KEYS:
        raise RuntimeError("R673A control variant run matrix changed")
    return lookup


def _fold_row(
    candidate: str,
    control: str,
    fold: str,
    year: str,
    lookup: Mapping[tuple[str, str, str], Mapping[str, Any]],
    cand_years: Mapping[str, float],
    ctrl_years: Mapping[str, float],
) -> dict[str, Any]:
    cand, ctrl = lookup[(candidate, fold, "2x")], lookup[(control, fold, "2x")]
    fold_delta = round(
        (
            _yearly(cand, (year,), f"candidate {fold}")[year]
            - _yearly(ctrl, (year,), f"control {fold}")[year]
        )
        * 100.0,
        8,
    )
    train_delta = round((cand_years[year] - ctrl_years[year]) * 100.0, 8)
    return {
        "fold": fold,
        "year": year,
        "fold_delta_pp": fold_delta,
        "continuous_train_delta_pp": train_delta,
        "sign_conflict": (fold_delta > 1e-12 and train_delta < -1e-12)
        or (fold_delta < -1e-12 and train_delta > 1e-12),
        "candidate_trade_count": _int(cand.get("trade_count"), "fold candidate trade_count"),
        "control_trade_count": _int(ctrl.get("trade_count"), "fold control trade_count"),
    }


def _summary(
    research_id: str,
    source: Mapping[str, Any],
    control: str,
    reference: Mapping[tuple[str, str], Mapping[str, Any]],
) -> dict[str, Any]:
    if (
        source.get("research_id") != research_id
        or source.get("research_type") != "diagnostic_simulation"
        or source.get("conclusion") != "diagnostic_only"
    ):
        raise RuntimeError(f"{research_id} source identity/type/conclusion changed")
    candidate, runs = _candidate_runs(source, control)
    for window, cost in RUN_KEYS:
        current, expected = runs[(control, window, cost)], reference[(window, cost)]
        if any(
            current.get(field) != expected.get(field)
            for field in ("run_id", "manifest_sha256", "start", "end")
        ):
            raise RuntimeError(f"{research_id} control run identity mismatch: {window}|{cost}")
    selection = _selection_info(source, candidate)
    cand_train, ctrl_train = runs[(candidate, "train", "2x")], runs[(control, "train", "2x")]
    cand_years, ctrl_years = (
        _yearly(cand_train, ("2022", "2023", "2024"), "candidate train"),
        _yearly(ctrl_train, ("2022", "2023", "2024"), "control train"),
    )
    folds = [
        _fold_row(candidate, control, fold, year, runs, cand_years, ctrl_years)
        for fold, year in FOLD_YEARS
    ]
    profiles = _obj(
        _obj(source["metrics"].get("risk_return"), "risk_return").get("profiles"), "profiles"
    )
    if set(profiles) != {candidate, control}:
        raise RuntimeError(f"{research_id} risk profile control mismatch")
    risk = {name: _risk(profiles, name) for name in (candidate, control)}
    if (
        _int(runs[(candidate, "full", "2x")].get("trade_count"), "full candidate trade_count")
        != risk[candidate]["trade_count"]
        or _int(runs[(control, "full", "2x")].get("trade_count"), "full control trade_count")
        != risk[control]["trade_count"]
    ):
        raise RuntimeError(f"{research_id} full trade_count mismatch")
    return {
        "research_id": research_id,
        "conclusion": source["conclusion"],
        "candidate_variant": candidate,
        "control_variant": control,
        "selection": selection,
        "train_2x": {
            "annual_excess_delta_pp": _delta_pp(
                cand_train["metrics"].get("excess_hs300_annual"),
                ctrl_train["metrics"].get("excess_hs300_annual"),
                "train excess",
            ),
            "total_return_delta_pp": _delta_pp(
                cand_train["metrics"]["comparison"].get("strategy_return"),
                ctrl_train["metrics"]["comparison"].get("strategy_return"),
                "train total return",
            ),
            "candidate_trade_count": _int(
                cand_train.get("trade_count"), "candidate train trade_count"
            ),
            "control_trade_count": _int(ctrl_train.get("trade_count"), "control train trade_count"),
        },
        "folds": folds,
        "full_2x_risk": {
            "candidate": risk[candidate],
            "control": risk[control],
            "delta_pp": {
                "annualized_return": round(
                    (risk[candidate]["annualized_return"] - risk[control]["annualized_return"])
                    * 100.0,
                    8,
                ),
                "max_drawdown": round(
                    (risk[candidate]["max_drawdown"] - risk[control]["max_drawdown"]) * 100.0, 8
                ),
            },
        },
        "sign_conflict_count": sum(row["sign_conflict"] for row in folds),
    }


def build_attribution(
    sources: Mapping[str, Mapping[str, Any]],
    *,
    control_result: Mapping[str, Any],
    r683_amendment: Mapping[str, Any],
    result_hashes: Mapping[str, str],
) -> dict[str, Any]:
    if tuple(sources) != SOURCE_IDS:
        raise RuntimeError("fixed 11-source universe changed")
    control = _obj(
        _obj(control_result.get("metrics"), "control metrics").get("design"), "control design"
    ).get("control_variant")
    if not isinstance(control, str) or not control:
        raise RuntimeError("control variant missing")
    reference = _control_reference(control_result, control)
    rows = r683_amendment.get("rows")
    if not isinstance(rows, list) or len(rows) != 1:
        raise RuntimeError("R683 amendment rows changed")
    row = _obj(rows[0], "R683 amendment row")
    selected = _selection_info(sources["R683"], _candidate_runs(sources["R683"], control)[0])
    expected_path = (RESEARCH_DIR / SOURCE_RESULTS["R683"]).as_posix()
    if (
        row.get("round") != "R683"
        or row.get("result") != expected_path
        or row.get("result_sha256") != result_hashes.get("source_r683_result_sha256")
        or row.get("conclusion_unchanged") != sources["R683"].get("conclusion")
        or row.get("selected_variant_unchanged") != selected["selected_variant"]
        or row.get("validation_status_unchanged")
        != selected["validation_confirmation"].get("status")
    ):
        raise RuntimeError("R683 amendment lineage mismatch")
    rounds = [_summary(rid, sources[rid], control, reference) for rid in SOURCE_IDS]
    conflicts = sum(row["sign_conflict_count"] for row in rounds)
    return {
        "mode": "read_only_published_fold_path_attribution",
        "not_blind_already_read": True,
        "control_research_id": "R673A",
        "control_variant": control,
        "rounds": rounds,
        "coupling_summary": {
            "round_count": len(rounds),
            "fold_alignment_pair_count": len(rounds) * 3,
            "sign_conflict_pair_count": conflicts,
            "rounds_with_sign_conflict": sum(row["sign_conflict_count"] > 0 for row in rounds),
        },
        "boundaries": {
            "descriptive_only": True,
            "causal_claim": False,
            "single_window_veto": False,
            "validation_or_recent_used_for_selection": False,
            "new_returns_or_backtests": False,
            "new_replay_grid_binding_or_promotion": False,
        },
    }


def preregistration_payload(
    *,
    identity: Mapping[str, str] | None = None,
    runner_sha256: str | None = None,
    root: Path | None = None,
) -> dict[str, Any]:
    root = Path(root or ROOT)
    hashes = dict(identity or source_identity_hashes(root))
    if set(hashes) != set(identity_hash_keys()):
        raise RuntimeError("R687 preregistration identity keys changed")
    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": "11 个已发布因子增量在独立三折与连续 train 年度路径上的方向是否一致？",
        "hypothesis": "独立分折和连续训练期对应年份的增量总收益至少有一对反号。所有差异仅作说明。",
        "study_scope": "research_only",
        "runner": RUNNER,
        "runner_sha256": runner_sha256 or _sha(Path(__file__).resolve()),
        "data_source": "project_frozen_published_r675a_r685_results_plus_r673a_equal_control",
        "input_hashes": hashes,
        "parameters": {
            "comparison": {
                "control_research_id": "R673A",
                "control_result": CONTROL_RESULT,
                "sources": [
                    {"research_id": rid, "result": name} for rid, name in SOURCE_RESULTS.items()
                ],
                "folds": [{"fold": f, "year": y} for f, y in FOLD_YEARS],
                "blind": False,
                "already_read": True,
                "validation_or_recent_used_for_selection": False,
            },
            "analysis_methods": {
                "selection": "metrics.selection.points[0]",
                "published_increment": "mean_incremental_excess_annual / compounded_incremental_return",
                "train": "runs train 2x excess_hs300_annual and comparison.strategy_return",
                "fold_path": "candidate-control yearly.strategy_return in pp; F1/F2/F3 = 2022/2023/2024",
                "risk": "risk_return.profiles full 2x",
            },
            "standard_validation": {
                "suite_version": "v1",
                "gbm": {
                    "required": False,
                    "status": "not_applicable",
                    "reason": "read-only frozen-result attribution",
                },
                "parameter_mc": {
                    "status": "not_applicable",
                    "reason": "no parameter selection or grid",
                },
            },
        },
        "sample": {
            "source_count": 11,
            "source_ids": list(SOURCE_IDS),
            "fixed_published_results": True,
        },
        "execution": {
            "matching": "open_t+1",
            "cost_multiplier": 2.0,
            "cost_stress_multiplier": 3.0,
            "cost_warning_multiplier": 5.0,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "synthetic_model": None,
        "gates": {
            "diagnostic_only": True,
            "source_hashes_verified": True,
            "new_returns_computed": False,
            "new_backtests_executed": 0,
            "replay_executed": 0,
            "grid_executed": 0,
            "binding_changed": False,
            "promotion_changed": False,
            "single_window_veto_used": False,
            "validation_recent_used_for_selection": False,
        },
        "falsification_checks": [
            "任一源 result/sidecar、R673A 控制、R683 amendment、runner、test、plan 或 spec 哈希不一致时 fail-closed。",
            "候选与控制不匹配、run matrix 不完整、年度缺失或必需数值缺失/布尔/非有限时 fail-closed。",
            "出现新回测、replay、网格、选参、晋升、active、订单或纸面目标时 gate fail。",
            "单窗、validation 或 recent 不得否决候选；本报告只描述路径差异。",
        ],
        "output_policy": output_policy(),
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    return payload


def design_check(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    hashes = source_identity_hashes(root)
    prereg = root / PREREG
    match = None
    if prereg.exists():
        _sidecar(prereg)
        match = json.loads(prereg.read_text(encoding="utf-8")).get("input_hashes") == hashes
        if not match:
            raise RuntimeError("R687 source identity hashes do not match frozen preregistration")
    return {
        "research_id": RESEARCH_ID,
        "source_identity_verified": True,
        "input_hash_count": len(hashes),
        "preregistration_exists": prereg.exists(),
        "preregistration_input_hashes_match": match,
        "conclusions_computed": False,
    }


def freeze_preregistration(root: Path | None = None) -> Path:
    from app.factor_research.locking import FileLock, atomic_write_json, atomic_write_sidecar
    from app.factor_research.research_contract import ResearchPreregistration

    root, path = Path(root or ROOT), Path(root or ROOT) / PREREG
    payload = ResearchPreregistration.model_validate(preregistration_payload(root=root))
    with FileLock(root / "data/factor_research/.write.lock"):
        if path.exists() or path.with_name(path.name + ".sha256").exists():
            raise FileExistsError(f"R687 preregistration already exists: {path.name}")
        atomic_write_json(path, payload.model_dump(mode="json"))
        atomic_write_sidecar(path)
    return path


def build_result_payload(root: Path | None = None) -> dict[str, Any]:
    from app.factor_research.research_contract import ResearchResultEnvelope
    from app.factor_research.standard_validation import build_standard_validation_receipt

    root = Path(root or ROOT)
    prereg_path = root / PREREG
    prereg_hash = _sidecar(prereg_path)
    hashes = source_identity_hashes(root)
    if json.loads(prereg_path.read_text(encoding="utf-8")).get("input_hashes") != hashes:
        raise RuntimeError("R687 preregistration input hashes changed")
    sources = {rid: _load(root / RESEARCH_DIR / name) for rid, name in SOURCE_RESULTS.items()}
    attribution = build_attribution(
        sources,
        control_result=_load(root / RESEARCH_DIR / CONTROL_RESULT),
        r683_amendment=_load(root / RESEARCH_DIR / AMENDMENT),
        result_hashes=hashes,
    )
    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "runner": RUNNER,
        "runner_sha256": _sha(Path(__file__).resolve()),
        "preregistration_sha256": prereg_hash,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "conclusion": "diagnostic_only",
        "gate_results": {
            "source_identity_verified": True,
            "source_count": 11,
            "new_returns_computed": False,
            "new_backtests_executed": 0,
            "replay_executed": 0,
            "grid_executed": 0,
            "binding_changed": False,
            "promotion_changed": False,
            "single_window_veto_used": False,
            "validation_recent_used_for_selection": False,
            "r683_amendment_bound": True,
        },
        "metrics": {
            "standard_validation": build_standard_validation_receipt(
                {"status": "not_applicable", "reason": "read-only frozen-result attribution"},
                {"status": "not_applicable", "reason": "no parameter selection or grid"},
                artifacts=[],
            ),
            "attribution": attribution,
        },
        "source_result_hashes": sorted(
            {hashes[f"source_{rid.lower()}_result_sha256"] for rid in SOURCE_IDS}
            | {hashes["r673a_result_sha256"], hashes["r683_amendment_sha256"]}
        ),
        "formal_evidence": None,
        "known_limits": [
            "R687 is derived_analysis_only; existing reports were already read and this is not a blind test.",
            "Only frozen published fields are read; no new return series, backtest, replay, grid, binding or promotion exists.",
            "Fold and continuous-train differences are descriptive paths, not causal effects.",
            "Fixed current 283 constituents through 2026-11-05. Survivorship and selection bias remain.",
            "Validation and recent windows are not used for selection or vetoes.",
        ],
        "negative_knowledge": [
            "A fold/continuous sign conflict cannot identify the cause of the difference and cannot be used to reselect.",
            "R683 remains a published train winner with validation not_confirmed and same cash-quality axis.",
            "Absence of a conflict would not promote any candidate; presence of a conflict is not a single-window veto.",
        ],
        "output_policy": output_policy(),
    }
    ResearchResultEnvelope.model_validate(payload)
    return payload


def render_markdown(payload: Mapping[str, Any]) -> str:
    attr = payload["metrics"]["attribution"]
    summary = attr["coupling_summary"]
    lines = [
        "# R687 分段与连续训练期的收益差异",
        "",
        f"{summary['round_count']} 轮中有 {summary['rounds_with_sign_conflict']} 轮出现方向相反的年份，共 {summary['sign_conflict_pair_count']} / {summary['fold_alignment_pair_count']} 对。",
        "固定 283 只当前成分，历史截至 2026-11-05，存在幸存者和选择偏差。已阅读原报告，属于事后归因。",
        "共用 K7 等权控制，年份和样本重叠。无新回测、重放、选参或晋升。",
        "",
        "## 训练期收益差（候选减控制，2x 成本，百分点）",
        "",
        "前两列为原选择指标，随后两列来自连续 train 的运行摘要。各年按 yearly.strategy_return 比较独立回测与连续路径，2022 从 5 月 5 日开始。只有正负相反才计入，零差异不计。",
        "",
        "| 轮次 | 三折平均年化超额差 | 三折复合收益差 | 连续年化超额差 | 连续总收益差 | 2022 分段 / 连续 | 2023 分段 / 连续 | 2024 分段 / 连续 | 反号数 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in attr["rounds"]:
        sel = row["selection"]
        cells = " | ".join(
            f"{item['fold_delta_pp']:+.4f} / {item['continuous_train_delta_pp']:+.4f}"
            for item in row["folds"]
        )
        lines.append(
            f"| {row['research_id']} | {sel['mean_incremental_excess_annual_pp']:+.4f} | {sel['compounded_incremental_return_pp']:+.4f} | {row['train_2x']['annual_excess_delta_pp']:+.4f} | {row['train_2x']['total_return_delta_pp']:+.4f} | {cells} | {row['sign_conflict_count']} |"
        )
    lines.extend(
        [
            "",
            "独立回测从现金开始并在期末结算。仅凭年度数据无法分离持仓延续、交易替换和结算成本的贡献。路径差异不单独否决因子。保持原训练选择、验证状态和 active=null。",
            "",
        ]
    )
    return "\n".join(lines)


def run_study(root: Path | None = None) -> dict[str, Any]:
    from app.factor_research.research_contract import (
        ResearchPreregistration,
        ResearchResultEnvelope,
        publish_research_artifacts,
    )

    root = Path(root or ROOT)
    prereg_path = root / PREREG
    _sidecar(prereg_path)
    prereg = ResearchPreregistration.model_validate_json(prereg_path.read_bytes())
    if (
        prereg.research_id != RESEARCH_ID
        or prereg.research_type != RESEARCH_TYPE
        or prereg.runner_sha256 != _sha(Path(__file__).resolve())
    ):
        raise RuntimeError("R687 preregistration identity changed")
    payload = build_result_payload(root)
    published = publish_research_artifacts(
        root / "data",
        preregistration_path=prereg_path,
        result=ResearchResultEnvelope.model_validate(payload),
        markdown=render_markdown(payload),
        operation="r687_fold_path_attribution_published",
    )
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
    parser.add_argument("--design-check", action="store_true")
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--run", action="store_true")
    args = parser.parse_args()
    if sum((args.design_check, args.freeze_preregistration, args.run)) != 1:
        parser.error("choose exactly one of --design-check, --freeze-preregistration, --run")
    if args.design_check:
        print(json.dumps(design_check(), ensure_ascii=False, indent=2))
        return 0
    if args.freeze_preregistration:
        path = freeze_preregistration()
        print(
            json.dumps(
                {
                    "research_id": RESEARCH_ID,
                    "preregistration": str(path.relative_to(ROOT)),
                    "sha256": _sidecar(path),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    payload = run_study()
    print(
        json.dumps(
            {
                "research_id": RESEARCH_ID,
                "conclusion": payload["conclusion"],
                "sign_conflict_pair_count": payload["metrics"]["attribution"]["coupling_summary"][
                    "sign_conflict_pair_count"
                ],
                "published": payload["published"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
