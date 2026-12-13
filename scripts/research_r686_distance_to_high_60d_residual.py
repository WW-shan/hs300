#!/usr/bin/env python3
"""R686: one 60-session drawdown-recovery tilt on the frozen K7 score."""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import tempfile
from datetime import datetime
from pathlib import Path

import polars as pl
from pydantic_core import to_jsonable_python

ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT / "scripts", ROOT / "backend"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import research_r672_scoring as scoring  # noqa: E402
import research_r673_runtime_score_weight as runtime  # noqa: E402

from app.factor_research.standard_parameter_mc import (  # noqa: E402
    build_standard_parameter_artifacts,
)

RESEARCH_TYPE = "diagnostic_simulation"
RESEARCH_ID = "R686"
RUNNER = "scripts/research_r686_distance_to_high_60d_residual.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r686_distance_to_high_60d_preregistration.json"
)
PREREG_PATH = ROOT / RESEARCH_PREREGISTRATION
RESEARCH_DIR = PREREG_PATH.parent
PREFIX = "r686_distance_to_high_60d"
RESULT_PATH = RESEARCH_DIR / f"{PREFIX}_result.json"
MARKDOWN_PATH = RESULT_PATH.with_suffix(".md")
ATTEMPT_PATH = RESEARCH_DIR / f"{PREFIX}_attempt.json"
FACTOR_ID = "distance_to_high_60d"
CANDIDATE_VARIANT = "distance_to_high_60d_low_rank_core_residual_w0p05"
CONTROL_VARIANT = runtime.CONTROL_VARIANT
VARIANTS = (CONTROL_VARIANT, CANDIDATE_VARIANT)
BASELINE_SCORE_FIELD = runtime.SCORE_FIELD
SCORE_FIELD = f"r686_{CANDIDATE_VARIANT}_score"
RAW_RANK_FIELD = f"_{PREFIX}_low_raw_rank"
RESIDUAL_RAW_FIELD = f"_{PREFIX}_rank_core_residual_raw"
RESIDUAL_RANK_FIELD = f"_{PREFIX}_rank_core_residual_rank"
HYPOTHESIS = (
    "相对60日最高收盘价回撤较深的股票可能有修复空间，低向残差加入K7后可提高成本后训练收益。"
)
LIMITS = [
    "仅固定当前283只，历史至2026-11-05，有幸存者和选择偏差，不能推断独立样本外表现。",
    "R661A 的 state_candidate 是事后标签，未验证。方向仅来自训练期 train_raw_ic。",
    "R680 的20日端点反转未入选。60日峰值回撤与它同属价格族，未控制动量，不能证明独立增量。",
    "R683 仍为训练入选、验证未确认的观察候选。全期与近期数据仅披露。",
    "无杠杆，无联网采集、同步、定时任务、订单、纸面目标或激活。",
]


def _execution_adapter():
    # R675's helpers read module constants. Keep the instance private to this round.
    spec = importlib.util.spec_from_file_location(
        "_r686_execution", ROOT / "scripts/research_r675_vwap_bias_reverse.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.RESEARCH_ID = RESEARCH_ID
    module.CANDIDATE_VARIANT = CANDIDATE_VARIANT
    module.VARIANTS = VARIANTS
    module.FACTOR_ID = FACTOR_ID
    module.FACTOR_MODE = "rank-core-residual"
    module.SCORE_FIELD = SCORE_FIELD
    module.RAW_RANK_FIELD = RESIDUAL_RANK_FIELD
    module.EXPECTED_FACTOR_DEFINITION = (
        "sha256:2cb06bd235a119e4710d53643edc578090f6e810a42b6e3e1d3783d3dab49ad4"
    )
    module.EXPECTED_TRAIN_PARTIAL_NW_T = 1.445161
    return module


engine = _execution_adapter()
shared = engine.shared
run_plan = engine.run_plan


def candidate_factor_binding(root=ROOT):
    binding = engine.candidate_factor_binding(root)
    source = engine._read_r661a_factor_row(root)
    orientation = source["orientation"]
    if (
        orientation["selected_orientation"] != "train_raw_ic"
        or orientation["recent_used"]
        or orientation["validation_used"]
        or source["pit_status"] != "not_applicable"
        or source["future_data_status"] != "clear"
    ):
        raise RuntimeError("R661A price definition or training orientation drift")
    return {
        **binding,
        **orientation,
        "formula": "close / rolling_max(close, 60) - 1",
        "pit_basis": "daily close only",
        "declared_direction": source["declared_direction"],
        "coverage_limited": min(binding["coverage_windows"].values()) < 1,
        "coverage_limited_reason": None,
        "source_state_alpha_status": source["state_alpha_status"],
        "candidate_decision": source["candidate_decision"],
        "candidate_decision_reason": source["candidate_decision_reason"],
        "inherits_posthoc_state_label": False,
        "baseline_signed_mean_corr": source["baseline_correlation"]["mean_signed"],
        "residual_semantics": "daily low percentile on rank(core_score), OLS with intercept, then high percentile",
    }


def _candidate_raw_rank_frame(frame):
    return engine.candidate_rank_frame(frame).rename({RESIDUAL_RANK_FIELD: RAW_RANK_FIELD})


def _residual(frame):
    return scoring.residualize_candidate_rank(
        _candidate_raw_rank_frame(frame), RAW_RANK_FIELD, RESIDUAL_RAW_FIELD, RESIDUAL_RANK_FIELD
    )


def candidate_rank_frame(frame):
    return _residual(frame)[0]


def _materialize_candidate_scores(panel):
    ranked, diagnostic = _residual(panel)
    num, den = shared._base_terms_expr()
    base = shared._composite_score_expr(numerator=num, denominator=den)
    error = ranked.select((base - pl.col(BASELINE_SCORE_FIELD)).abs().max()).item()
    if runtime._number(error) is None or error > 1e-9:
        raise RuntimeError("K7 baseline score changed")
    score = shared._composite_score_expr(
        numerator=num,
        denominator=den,
        candidate_rank=pl.col(RESIDUAL_RANK_FIELD),
        candidate_weight=engine.CANDIDATE_WEIGHT,
    )
    scored = ranked.with_columns(score.alias(SCORE_FIELD)).sort(["date", "symbol"])
    return scored, {
        **engine._score_diagnostics(scored),
        "base_score_reconstruction_max_abs_diff": error,
        "residual_summary": {k: v for k, v in diagnostic.items() if k != "dates"},
    }


def _daily_correlation(panel, left, right):
    pairs = panel.filter(pl.col(left).is_finite() & pl.col(right).is_finite())
    values = (
        pairs.group_by("date")
        .agg(pl.corr(left, right, method="spearman").alias("rho"), pl.len().alias("n"))
        .filter((pl.col("n") >= 30) & pl.col("rho").is_finite())
        .sort("date")["rho"]
    )
    return {
        "n_dates": len(values),
        "mean": values.mean(),
        "mean_abs": values.abs().mean(),
        "max_abs": values.abs().max(),
    }


def check_coverage(coverage):
    windows = coverage["window_candidate_coverage"]
    if (
        set(windows) != set(runtime.ALL_WINDOWS)
        or any(runtime._number(v) != 1 for v in windows.values())
        or coverage["coverage_limited"] is not False
        or coverage["coverage_limited_reason"] is not None
        or coverage["zero_fill"] is not False
    ):
        raise RuntimeError("R686 research-window coverage differs from the frozen price panel")


def _load_candidate_prepared(root=ROOT):
    loaded = runtime._load_prepared(root)
    factors, _ = shared._r661a()._build_r661_factor_panel(root, cutoff=shared.CUTOFF)
    panel = loaded["panel"].join(
        factors.select("date", "symbol", FACTOR_ID, pl.col("momentum_20d").alias("_momentum")),
        on=["date", "symbol"],
        how="left",
        validate="1:1",
    )
    scored, diag = _materialize_candidate_scores(panel)
    windows = {w: r["candidate_coverage"] for w, r in diag["windows"].items()}
    coverage = {
        "window_candidate_coverage": windows,
        "panel_including_warmup": diag["candidate_coverage_full"],
        "coverage_limited": min(windows.values()) < 1,
        "coverage_limited_reason": None,
        "zero_fill": False,
    }
    check_coverage(coverage)
    if any(row["score_coverage"] != 1 for row in diag["windows"].values()):
        raise RuntimeError("R686 composite score unavailable")
    prepared, matrix, binding = engine._extend_prepared(loaded, scored)
    train = engine._window_rows(scored, *runtime.OUTER_WINDOWS["train"])
    return {
        **loaded,
        "panel": scored,
        "prepared_by_window": prepared,
        "prepared_matrix": matrix,
        "score_binding": binding,
        "candidate_binding": candidate_factor_binding(root),
        "candidate_coverage": coverage,
        "score_diagnostics": diag,
        "score_fingerprint": runtime.canonical_sha256(binding),
        "train_momentum_20d_daily_rank_correlation": _daily_correlation(
            train, FACTOR_ID, "_momentum"
        ),
        "raw_residual_daily_rank_correlation": _daily_correlation(
            scored, RAW_RANK_FIELD, RESIDUAL_RANK_FIELD
        ),
    }


def selection_protocol():
    return {
        **scoring.selection_protocol(),
        "version": "r686_peak_drawdown_return_first_v1",
        "validation_policy": "selected_absolute_excess_and_increment_positive",
        "continuous_train": "disclosure_only",
    }


engine.selection_protocol = selection_protocol


def select_candidate_increment(point):
    result = engine.select_vwap_bias_increment(point)
    result["risk_return_pareto_frontier"] = (
        [CANDIDATE_VARIANT] if result["selection_eligible"] else []
    )
    if not result["selection_eligible"]:
        result["no_winner_reason"] = "non_positive_or_missing_train_increment"
    return result


def _parameter_artifacts(parameter_mc, output_directory):
    points = parameter_mc["grid"]
    for row in points:
        for window in ("train", "validation"):
            runtime._required_metric(row, (window, "stats", "annual_return"))
    built = build_standard_parameter_artifacts(
        {"points": points, "bootstrap": parameter_mc.get("bootstrap", {})},
        output_directory,
        prefix=PREFIX,
    )
    paths = [output_directory / item["path"] for item in built]
    # Unknown drawdowns have no point in the risk chart.
    if any(runtime._number(row["train"]["stats"].get("max_drawdown")) is None for row in points):
        from app.factor_research.standard_validation import plot_parameter_pareto

        known = [
            {
                "train_return": row["train"]["stats"]["annual_return"],
                "mdd": row["train"]["stats"]["max_drawdown"],
            }
            for row in points
            if runtime._number(row["train"]["stats"].get("max_drawdown")) is not None
        ]
        plot_parameter_pareto(known, paths[1])
        runtime._annotate_parameter_artifacts([paths[1]], "Unknown drawdowns excluded")
    if parameter_mc.get("selected") is None:
        shared._annotate_no_selected_candidate(paths)
    for row, path in zip(built, paths, strict=True):
        row["sha256"] = runtime.sha256(path)
    return built, [(path.name, path.read_bytes()) for path in paths]


SOURCES = (
    "r634a_core_orthogonality_screen",
    "r657a_k6_cash_quality",
    "r661a_full_library_incremental_screen",
    "r673a_runtime_score_weight_recovery",
    "r675a_vwap_bias_recovery",
    "r676_vol_price_corr_residual_v5",
    "r677a_turnover_z",
    "r678_analyst_rating",
    "r679_cash_flow_stability",
    "r680_momentum_20d",
    "r681_net_debt_improvement",
    "r682_log_amount",
    "r683_accrual",
    "r684_ocf_ni",
    "r685_dividend_ttm_cash",
)
VALIDATION = {
    "suite_version": "v1",
    "gbm": {
        "required": False,
        "status": "not_applicable",
        "reason": "Fixed historical diagnostic only",
    },
    "parameter_mc": {
        "required": False,
        "status": "fixed_frozen",
        "reason": "One fixed candidate and the original equal control",
    },
}


def _preregistration_payload(root=ROOT, *, loaded=None):
    if root != ROOT:
        raise ValueError("R686 requires the repository root")
    if loaded is None:
        loaded = _load_candidate_prepared(root)
    # Reuse the v0.4.4 inputs, never the sizing experiment's gates or design.
    base = runtime._preregistration_payload(root)
    hashes = base["input_hashes"]
    sources = {
        name: runtime.verify_sidecar(RESEARCH_DIR / f"{name}_result.json") for name in SOURCES
    }
    hashes.update(sources)
    hashes["r683_amendment"] = runtime.verify_sidecar(
        RESEARCH_DIR / "r683_result_label_amendment_2026-12-13.json"
    )
    paths = {
        "test": ROOT / "backend/tests" / ("test_" + Path(RUNNER).name),
        "runner": ROOT / RUNNER,
        **{
            kind: ROOT
            / "docs/superpowers"
            / kind
            / "2026-12-14-r686-distance-to-high-60d-residual.md"
            for kind in ("plans", "specs")
        },
    }
    hashes.update({f"r686_{key}_sha256": runtime.sha256(path) for key, path in paths.items()})
    helpers = base["parameters"]["bound_research_helpers"]
    for module in (engine, scoring, engine.recovery):
        path = Path(module.__file__)
        helpers[path.relative_to(root).as_posix()] = {
            "owner_research_id": RESEARCH_ID,
            "role": "execution, ranking or replay helper",
            "sha256": runtime.sha256(path),
        }
    records = [
        {k: row[k] for k in ("key", "run_id", "manifest_sha256", "manifest_path")}
        for row in engine.control_records(root)
    ]
    prepared = engine.prepare_candidate_bindings(loaded)
    if loaded["current_runtime_binding"] != base["parameters"]["runtime_code_binding"]:
        raise RuntimeError("runtime changed during preparation")
    params = {
        **{
            k: loaded[k]
            for k in (
                "candidate_binding",
                "candidate_coverage",
                "score_fingerprint",
                "score_diagnostics",
                "raw_residual_daily_rank_correlation",
                "train_momentum_20d_daily_rank_correlation",
            )
        },
        "source_results": sources,
        "portfolio_binding_required": True,
        "runtime_code_binding": loaded["current_runtime_binding"],
        "bound_research_helpers": helpers,
        "prepared_matrix_binding": {
            "windows": loaded["prepared_matrix"],
            "score_binding": loaded["score_binding"],
        },
        "prepared_signatures": {
            k: runtime.canonical_sha256(to_jsonable_python(v["prepared_signature"]))
            for k, v in prepared.items()
        },
        "control_variant": CONTROL_VARIANT,
        "candidate_variant": CANDIDATE_VARIANT,
        "control_manifest_reuse": records,
        "run_plan": run_plan(),
        "run_budget": run_plan()["counts"],
        "execution": {**runtime.FROZEN_EXECUTION, "position_sizing": "equal", "hs300": False},
        "selection_protocol": selection_protocol(),
        "standard_validation": VALIDATION,
        "bootstrap": {
            "block_size": 20,
            "paths": 2000,
            "seed_base": 68600,
            "windows": list(runtime.OUTER_WINDOWS),
        },
        "data_policy": {
            "fixed_symbols": 283,
            "cutoff": str(shared.CUTOFF),
            "network": False,
            "schedule": False,
            "local_only": True,
        },
    }
    return engine.ResearchPreregistration.model_validate(
        {
            "research_id": RESEARCH_ID,
            "research_type": RESEARCH_TYPE,
            "runner": RUNNER,
            "runner_sha256": hashes["r686_runner_sha256"],
            "question": "60日峰值回撤低向残差以0.05加入K7，对比等权控制能否提高成本后训练收益？",
            "hypothesis": HYPOTHESIS,
            "study_scope": "research_only",
            "data_source": "local_fixed_283_K7_v044",
            "input_hashes": hashes,
            "parameters": params,
            "sample": base["sample"],
            "execution": base["execution"],
            "gates": {
                "selection": selection_protocol(),
                "known_limits": LIMITS,
                "formal_chain": {**base["gates"]["formal_chain"], "new_runs": 12, "reuse": 12},
            },
            "falsification_checks": [
                "两项训练增量须同时为正，否则无赢家。",
                "验证仅确认，近期仅披露。",
                "同一控制重放、基线评分、候选矩阵或成交证据不匹配时停止。",
            ],
            "output_policy": runtime.output_policy(),
            "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        }
    ).model_dump(mode="json")


def preflight(loaded=None):
    digest = runtime.verify_sidecar(PREREG_PATH)
    frozen = json.loads(PREREG_PATH.read_bytes())
    current = _preregistration_payload(loaded=loaded)
    current["created_at"] = frozen["created_at"]
    if current != frozen:
        raise RuntimeError(
            f"R686 binding drift: {[k for k in current if current[k] != frozen.get(k)]}"
        )
    return {
        "status": "pass",
        "preregistration_sha256": digest,
        "counts": run_plan()["counts"],
        "score_fingerprint": current["parameters"]["score_fingerprint"],
    }


def _analysis(runs, selection):
    selected = selection["selected_variant"]
    bootstrap = {"status": "not_run_as_confirmation", "reason": "no_train_eligible_candidate"}
    if selected:
        bootstrap = {
            "status": "complete",
            "not_gated": True,
            "windows": {
                f"{w}_2x": engine.bootstrap_equity_curve(
                    runs[f"{selected}|{w}|2x"]["curve"],
                    block_size=20,
                    bootstrap_paths=2000,
                    seed=68600 + i,
                )
                for i, w in enumerate(runtime.OUTER_WINDOWS, 1)
            },
        }
    grid = []
    for variant in VARIANTS:
        folds = [runs[f"{variant}|{fold['id']}|2x"]["stats"] for fold in runtime.FOLDS]
        mdds = [runtime._number(f.get("max_drawdown")) for f in folds]
        grid.append(
            {
                "parameter": variant,
                "train": {
                    "stats": {
                        "annual_return": sum(f["annual_return"] for f in folds) / len(folds),
                        "max_drawdown": min(mdds) if None not in mdds else None,
                    }
                },
                "validation": shared._cost_view(runs[f"{variant}|validation|2x"], cost="2x"),
            }
        )
    mc = {
        **VALIDATION["parameter_mc"],
        "bootstrap": bootstrap,
        "grid": grid,
        "selected": selection["selected_point"],
        "selection_protocol": selection_protocol(),
        "recent_used_for_selection": False,
    }
    with tempfile.TemporaryDirectory() as tmp:
        artifacts, attachments = _parameter_artifacts(mc, Path(tmp))
    return engine.build_standard_validation_receipt(
        VALIDATION["gbm"], mc, artifacts=artifacts
    ), attachments


def _report(metrics):
    point = metrics["selection"]["points"][0]
    lines = [
        "# R686 60 日峰值回撤修复",
        "",
        HYPOTHESIS,
        "",
        f"训练三折平均增量年化超额 {100 * point['mean_incremental_excess_annual']:+.4f} pp，复合收益差 {100 * point['compounded_incremental_return']:+.4f} pp。",
        f"训练入选 {point['selected']}，验证 {metrics['validation_confirmation']['status']}。",
        "",
        "| 窗口 | 成本 | 组合 | 年化收益 | 年化超额 | 最大回撤 | Sharpe | 平均盈亏比 | Profit factor |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for variant, windows in metrics["risk_return"]["profiles"].items():
        for window, costs in windows.items():
            for cost, row in costs.items():
                values = [window, cost, "K7" if variant == CONTROL_VARIANT else "K7 + 峰值回撤"]
                for key in (
                    "annualized_return",
                    "annualized_excess",
                    "max_drawdown",
                    "sharpe",
                    "avg_win_loss_ratio",
                    "profit_factor",
                ):
                    value = row.get(key)
                    values.append(
                        "unknown"
                        if value is None
                        else format(value, ".4%" if len(values) < 6 else ".4f")
                    )
                lines.append("| " + " | ".join(values) + " |")
    return "\n".join([*lines, "", *LIMITS, ""])


def _run():
    if any(p.exists() for p in (RESULT_PATH, MARKDOWN_PATH, ATTEMPT_PATH)):
        raise FileExistsError("R686 has a result or attempt")
    loaded = _load_candidate_prepared()
    checked = preflight(loaded)
    design = json.loads(PREREG_PATH.read_bytes())["parameters"]
    benchmark = shared._r644()._r554()
    loaded.update(
        hs300=benchmark._load_hs300_returns(loaded["service"]),
        equal_weight=benchmark._load_equal_weight_returns(loaded["candidate_panel"]),
    )
    recorded = json.loads(engine.recovery.RESULT_PATH.read_bytes())["metrics"]["runs"]
    reference = {(r["window"], r["cost"]): r for r in recorded if r["variant"] == CONTROL_VARIANT}
    runs = {}
    for record in engine.control_records(ROOT):
        replay = engine.recovery._replay_one(loaded, record)
        original = reference[record["window"], record["cost"]]
        if (
            replay["metrics"]["comparison"]["curve_sha256"]
            != original["metrics"]["comparison"]["curve_sha256"]
        ):
            raise RuntimeError("R673A control curve differs")
        runs[record["key"]] = replay
    prepared = engine.prepare_candidate_bindings(loaded)
    for row in run_plan()["new_runs"]:
        key = f"{CANDIDATE_VARIANT}|{row['window']}|{row['cost']}"
        run = engine._formal_run(loaded, row, prepared[key])
        run.update(
            label=f"r686_{row['window']}_{row['cost']}",
            source="R686 candidate formal distance_to_high_60d low residual 0.05",
        )
        runs[key] = run
    if any(len({r[key] for r in runs.values()}) != 24 for key in ("run_id", "manifest_sha256")):
        raise RuntimeError("Incomplete R686 manifest grid")
    selection = select_candidate_increment(engine.aggregate_fold_point(runs))
    validation = engine.validation_confirmation(selection, runs)
    selection["validation_confirmation"] = validation
    receipt, attachments = _analysis(runs, selection)
    risk = engine.performance_analysis(runs, loaded["hs300"], loaded["runtime_fixed"]["industries"])
    metrics = {
        "design": design,
        "runs": [engine._public_run(r) for r in runs.values()],
        "risk_return": risk,
        "selection": selection,
        "validation_confirmation": validation,
        "standard_validation": receipt,
    }
    gates = {
        "new_formal_run_count": 12,
        "reused_manifest_count": 12,
        "active_version": None,
        "selected_variant": selection["selected_variant"],
        "validation_status": validation["status"],
        "validation_confirmed": validation["validation_confirmed"],
        "not_run_as_confirmation": validation["not_run_as_confirmation"],
    }
    result = engine.ResearchResultEnvelope(
        research_id=RESEARCH_ID,
        research_type=RESEARCH_TYPE,
        runner=RUNNER,
        runner_sha256=runtime.sha256(ROOT / RUNNER),
        preregistration_sha256=checked["preregistration_sha256"],
        generated_at=datetime.now().astimezone(),
        conclusion="diagnostic_only",
        gate_results=gates,
        metrics=metrics,
        source_result_hashes=list(design["source_results"].values()),
        known_limits=LIMITS,
        negative_knowledge=[
            f"R686 train selected={selection['selection_eligible']}, validation={validation['status']}. No same-axis follow-up grid."
        ],
        output_policy=runtime.output_policy(),
    )
    published = engine.publish_research_artifacts(
        ROOT / "data",
        preregistration_path=PREREG_PATH,
        result=result,
        markdown=_report(metrics),
        operation="r686_distance_to_high_60d_published",
        attachments=attachments,
    )
    return {
        "ledger_record_id": published.ledger_record_id,
        "result_sha256": published.result_sha256,
        "gates": gates,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    for name in ("design-check", "binding-check", "freeze-preregistration", "preflight", "run"):
        group.add_argument("--" + name, action="store_true")
    args = parser.parse_args(argv)
    if args.design_check:
        info = {
            "research_id": RESEARCH_ID,
            "candidate": candidate_factor_binding(),
            "counts": run_plan()["counts"],
            "output_policy": runtime.output_policy(),
        }
    elif args.binding_check or args.freeze_preregistration:
        payload = _preregistration_payload()
        if args.freeze_preregistration:
            engine._write_immutable(
                PREREG_PATH,
                (
                    json.dumps(
                        payload, ensure_ascii=False, allow_nan=False, sort_keys=True, indent=2
                    )
                    + "\n"
                ).encode(),
            )
        info = {
            k: payload["parameters"][k]
            for k in (
                "candidate_coverage",
                "score_fingerprint",
                "train_momentum_20d_daily_rank_correlation",
                "raw_residual_daily_rank_correlation",
                "run_budget",
            )
        }
    elif args.preflight:
        info = preflight()
    else:
        digest = runtime.verify_sidecar(PREREG_PATH)
        try:
            info = _run()
        except Exception as exc:
            if not RESULT_PATH.exists() and not ATTEMPT_PATH.exists():
                attempt = {
                    "research_id": RESEARCH_ID,
                    "status": "attempt_1_failed_before_result_publication",
                    "error": str(exc),
                    "runner_sha256": runtime.sha256(ROOT / RUNNER),
                    "preregistration_sha256": digest,
                    "impact": {"result_published": False},
                }
                engine._write_immutable(
                    ATTEMPT_PATH,
                    (json.dumps(attempt, ensure_ascii=False, indent=2) + "\n").encode(),
                )
            raise
    print(json.dumps(info, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
