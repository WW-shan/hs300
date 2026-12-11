#!/usr/bin/env python3
"""R666: one frozen ETF-share market-state historical statistical screen.

Only the frozen R659A K7 p10/c3 full 2x curve is replayed read-only. No new
formal run, portfolio gate, order, active version, acquisition, or schedule.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from datetime import date
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import research_r665_credit_state_screen as base  # noqa: E402
import research_r666_etf_share_state_stats as etf_stats  # noqa: E402

from app.factor_research.extended_parameter_data import (  # noqa: E402
    load_existing_ext_factors,
)

RESEARCH_ID = "R666"
RESEARCH_TYPE = "statistical_screen"
RUNNER = "scripts/research_r666_etf_share_state_screen.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r666_etf_share_state_screen_preregistration.json"
)
PREREG_PATH = ROOT / RESEARCH_PREREGISTRATION
RESULT_PATH = (
    ROOT / "data/factor_research/research/r666_etf_share_state_screen_result.json"
)
MARKDOWN_PATH = RESULT_PATH.with_suffix(".md")
ETF_FACTOR = "ext_alt_hs300_etf_share_chg_1m"
ETF_FIELD = "etf_share_chg_1m"
SPEC_PATH = (
    ROOT
    / "docs/superpowers/specs/2026-12-11-r666-etf-share-state-statistical-screen.md"
)
PLAN_PATH = (
    ROOT
    / "docs/superpowers/plans/2026-12-11-r666-etf-share-state-statistical-screen.md"
)
BUILDER_PATH = ROOT / "scripts/build_alt_factor_data.py"
LOADER_PATH = ROOT / "backend/app/factor_research/extended_parameter_data.py"
STATS_TEST_PATH = ROOT / "backend/tests/test_research_r666_etf_share_state_screen.py"
ETF_STATS_PATH = ROOT / "scripts/research_r666_etf_share_state_stats.py"
ETF_STATS_TEST_PATH = ROOT / "backend/tests/test_research_r666_etf_share_state_stats.py"
R665A_RESULT_PATH = (
    ROOT / "data/factor_research/research/r665a_credit_state_screen_result.json"
)
R661A_RESULT_PATH = (
    ROOT
    / "data/factor_research/research/r661a_full_library_incremental_screen_result.json"
)
R587C_RESULT_PATH = (
    ROOT
    / "data/factor_research/research/r587c_market_conditioner_ic_prescreen_result.json"
)
MARKET_FIELDS = {"etf_share": ETF_FIELD, **base.CONTROL_FIELDS}


def scientific_design() -> dict[str, Any]:
    design = dict(base.scientific_design())
    design.update(
        hypothesis="510300 月度份额扩张可能表征权益配置状态；若 train 不支持，则保留负知识，不反向或扩展份额期限。",
        method="single_etf_share_state_conditional_forward_excess_statistics",
        candidate=ETF_FACTOR,
        definition="510300 current monthly share snapshot / previous monthly snapshot - 1; high means above its trailing median",
        state=base.scientific_design()["state"],
        labels=base.scientific_design()["labels"],
        controls=base.scientific_design()["controls"],
        uncertainty=base.scientific_design()["uncertainty"],
        selection=base.scientific_design()["selection"],
        followup={
            "supported": "watch_candidate_only; separate preregistration required for at most one fixed state_gate_0p5 diagnostic",
            "unsupported": "retain_negative_knowledge; no reverse or etf_share_chg_3m posthoc suffix",
            "broad_vetoes_forbidden": [
                "monthly_profit",
                "single_window_mdd",
                "bootstrap",
                "concentration",
            ],
        },
        snapshot_semantics={
            "instrument": "510300",
            "effective_date": "snapshot_date_plus_one_calendar_day",
            "maximum_backward_carry_days": 45,
            "history": "monthly_snapshot_carried_over_trading_sessions",
            "252_sessions": "not_252_independent_monthly_observations",
            "publication_vintage_available": False,
        },
        staleness_policy="disclose_complete_unchanged_runs_latest_run_distinct_values_and_state_switches_no_posthoc_change",
        market_consistency="all_nonnull_same_date_values_must_agree_before_grouping",
    )
    return design


def known_limits() -> list[str]:
    return [
        "R666 是 statistical_screen；只解释冻结 K7 日超额的条件统计，不是新选股 alpha、组合回测或生产证据。",
        "固定当前 283 只 HS300 成分有幸存者偏差；historical_pit_claim=false。",
        "ETF 份额为月度快照向后携带，快照日+1生效与45天有效期只是冻结工程口径；没有发布 vintage，T-1 不等于完整历史可得性证明。",
        "252 个日级状态观测包含大量重复月值，不是 252 个独立月度样本；HAC/块置换不证明独立、因果或前向 OOS。",
        "20/60 日标签为算术和；条件差和年化差都不是新组合收益或成本后可交易结果。",
        "完整样本控制回归不填零；recent 的换手字段缺失只缩短披露样本，不改变 train-only 处置。",
        "仅使用截至 2026-11-05 的本地历史数据；不联网、不采集、不同步、不新增定时任务。",
        "GBM 和参数 Monte Carlo 不适用，因为没有新组合路径或参数搜索。",
    ]


def _catalog_binding() -> dict[str, Any]:
    catalog = json.loads(base.CATALOG_PATH.read_text(encoding="utf-8"))
    matches = [row for row in catalog["records"] if row["factor_id"] == ETF_FACTOR]
    if len(matches) != 1:
        raise RuntimeError("R666 ETF catalog entry is not unique")
    row = matches[0]
    if row["pit_status"] != "declared" or row["direction"] != "high":
        raise RuntimeError("R666 ETF direction/PIT declaration changed")
    return {
        key: row.get(key)
        for key in (
            "factor_id",
            "definition_fingerprint",
            "direction",
            "pit_status",
            "future_data_status",
        )
    }


def _preregistration_payload() -> dict[str, Any]:
    manifest = base._manifest_record()
    data = base._data_binding()
    inputs = {
        "source_r659a_result": base.verify_sidecar(base.R659A_RESULT_PATH),
        "source_manifest": base.EXPECTED_MANIFEST_SHA256,
        "source_curve": base.EXPECTED_CURVE_SHA256,
        "v8_config": data["config_sha256"],
        "v8_timeseries_through_cutoff": data["tree"]["sha256"],
        "factor_catalog": base.sha256(base.CATALOG_PATH),
        "statistics_helper": base.sha256(ROOT / base.STATS_RUNNER),
        "etf_statistics_helper": base.sha256(ETF_STATS_PATH),
        "etf_statistics_tests": base.sha256(ETF_STATS_TEST_PATH),
        "etf_builder": base.sha256(BUILDER_PATH),
        "extension_loader": base.sha256(LOADER_PATH),
        "r666_spec": base.sha256(SPEC_PATH),
        "r666_plan": base.sha256(PLAN_PATH),
        "r666_tests": base.sha256(STATS_TEST_PATH),
        "r665a_negative_knowledge": base.verify_sidecar(R665A_RESULT_PATH),
        "r661a_library_disposition": base.verify_sidecar(R661A_RESULT_PATH),
        "r587c_prior_conditioner_screen": base.verify_sidecar(R587C_RESULT_PATH),
    }
    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": "T-1 的 510300 月度份额扩张状态是否对应更高的未来 20/60 日 K7 超额，并在冻结 ERP/换手控制后保留正的 train 描述性增量？",
        "hypothesis": scientific_design()["hypothesis"],
        "study_scope": "research_only",
        "runner": RUNNER,
        "runner_sha256": base.sha256(Path(__file__).resolve()),
        "data_source": "project_frozen_r659a_replay_plus_explicit_local_v8_etf_share_snapshot",
        "input_hashes": inputs,
        "parameters": {
            **scientific_design(),
            "bound_research_helpers": {
                base.STATS_RUNNER: {
                    "owner_research_id": RESEARCH_ID,
                    "role": "unchanged_pure_t1_forward_label_hac_block_permutation",
                    "sha256": inputs["statistics_helper"],
                },
                str(ETF_STATS_PATH.relative_to(ROOT)): {
                    "owner_research_id": RESEARCH_ID,
                    "role": "monthly_carry_staleness_and_consistent_market_collapse",
                    "sha256": inputs["etf_statistics_helper"],
                },
            },
            "source": {
                "research_id": "R659A",
                "variant": "p10_c3",
                "window": "full",
                "cost": "2x",
                "manifest": manifest,
                "expected_curve_sha256": base.EXPECTED_CURVE_SHA256,
            },
            "extension_data": {
                **data,
                "etf_catalog": _catalog_binding(),
            },
            "known_limits": known_limits(),
            "historical_pit_claim": False,
            "new_formal_runs": 0,
        },
        "sample": {
            "windows": {
                name: [str(start), str(end)]
                for name, (start, end) in base.WINDOWS.items()
            },
            "cutoff": base.CUTOFF.isoformat(),
            "daily_excess": "strategy_daily_return_minus_hs300_daily_return",
            "survivorship_bias": "fixed_current_constituents_acknowledged",
        },
        "execution": {
            "matching": "none",
            "cost_multiplier": 2,
            "cost_stress_multiplier": None,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "gates": {
            "known_limits": known_limits(),
            "selection": scientific_design()["selection"],
            "method": scientific_design()["method"],
            "state": scientific_design()["state"],
            "labels": scientific_design()["labels"],
            "controls": scientific_design()["controls"],
            "uncertainty": scientific_design()["uncertainty"],
            "multiple_testing": "one candidate and two fixed horizons; no BH claim or threshold fishing",
            "diagnostic_only": True,
        },
        "falsification_checks": [
            "source saved/lookahead/execution timing and exact replay must match",
            "ETF and controls must come from explicit v8 cutoff dataset",
            "conflicting same-date nonnull market values fail closed",
            "T-1 state and controls; t+1..t+h complete labels cannot cross windows",
            "252 daily observations are not independent monthly samples; ties remain unknown",
            "HAC retains ordered state transitions and permutation blocks equal horizon",
            "only train determines disposition; no validation/recent/full selection",
            "new formal runs=0 and no gate/order/paper/active/production output",
        ],
        "output_policy": base.output_policy(),
        "created_at": base.datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    base.ResearchPreregistration.model_validate(payload)
    return payload


def freeze_preregistration() -> Path:
    if (
        PREREG_PATH.exists()
        or PREREG_PATH.with_name(PREREG_PATH.name + ".sha256").exists()
    ):
        raise FileExistsError(f"R666 preregistration already exists: {PREREG_PATH}")
    payload = _preregistration_payload()
    raw = (
        json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    ).encode()
    base._write_immutable(PREREG_PATH, raw)
    return PREREG_PATH


def _verify_preregistration() -> dict[str, Any]:
    prereg_hash = base.verify_sidecar(PREREG_PATH)
    prereg = base.ResearchPreregistration.model_validate_json(PREREG_PATH.read_bytes())
    if prereg.runner_sha256 != base.sha256(Path(__file__).resolve()):
        raise RuntimeError("R666 runner changed after preregistration")
    if prereg.input_hashes != _preregistration_payload()["input_hashes"]:
        raise RuntimeError("R666 input hashes changed after preregistration")
    for name, value in scientific_design().items():
        if prereg.parameters.get(name) != value:
            raise RuntimeError(f"R666 frozen design changed: {name}")
    if prereg.parameters["extension_data"] != {
        **base._data_binding(),
        "etf_catalog": _catalog_binding(),
    }:
        raise RuntimeError("R666 extension data changed")
    return {"preregistration": prereg, "preregistration_sha256": prereg_hash}


def _load_macro(dates: list[date]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    wide = load_existing_ext_factors(
        ROOT / "data", MARKET_FIELDS, dataset_id=base.DATASET_ID
    )
    collapsed = [
        etf_stats.collapse_market_factor_rows(
            wide.select("date", pl.col(field).alias(name)).to_dicts(), name
        )
        for name, field in MARKET_FIELDS.items()
    ]
    frame = pl.DataFrame(collapsed[0])
    for other in collapsed[1:]:
        frame = frame.join(pl.DataFrame(other), on="date", how="inner")
    if not frame.is_empty() and frame["date"].max() > base.CUTOFF:
        raise RuntimeError("R666 macro data is empty or exceeds cutoff")
    joined = pl.DataFrame({"date": dates}).join(frame, on="date", how="left")
    if joined.height != len(dates):
        raise RuntimeError("R666 macro join changed session count")
    missing = {name: 0 for name in MARKET_FIELDS}
    rows: list[dict[str, Any]] = []
    for row in joined.iter_rows(named=True):
        for name in MARKET_FIELDS:
            value = row[name]
            if value is None:
                missing[name] += 1
            elif isinstance(value, bool) or not math.isfinite(float(value)):
                raise RuntimeError(f"R666 nonfinite/boolean macro value: {name}")
        rows.append(row)
    runs: list[int] = []
    current = 0
    previous: float | None = None
    for row in rows:
        value = row["etf_share"]
        if value is None:
            if current:
                runs.append(current)
            current = 0
        else:
            current = current + 1 if value == previous else 1
        previous = value
    if current:
        runs.append(current)
    states = base._stats().rolling_t1_state(dates, [row["etf_share"] for row in rows])
    persistence = etf_stats.persistence_and_staleness(
        dates, [row["etf_share"] for row in rows], states
    )
    return rows, {
        "session_count": len(dates),
        "missing_by_field": missing,
        "etf_coverage_ratio": (len(dates) - missing["etf_share"]) / len(dates),
        "complete_unchanged_runs": {
            "count": len(runs),
            "max": max(runs, default=0),
            "median": float(sorted(runs)[len(runs) // 2]) if runs else None,
            "latest": runs[-1] if runs else 0,
            "distinct_values": len(
                {row["etf_share"] for row in rows if row["etf_share"] is not None}
            ),
        },
        "state_known_count": sum(row["high"] is not None for row in states),
        "state_unknown_count": sum(row["high"] is None for row in states),
        "state_switch_count": sum(
            1
            for index in range(1, len(states))
            if states[index - 1]["high"] is not None
            and states[index]["high"] is not None
            and states[index - 1]["high"] != states[index]["high"]
        ),
        "persistence": persistence,
        "independent_monthly_observation_claim": False,
        "publication_vintage_available": False,
    }


def _markdown(metrics: dict[str, Any], conclusion: str) -> str:
    def fmt(value: Any) -> str:
        return "n/a" if value is None else f"{float(value):.6f}"

    lines = [
        "# R666 ETF 份额状态历史统计筛选",
        "",
        f"- 结论：`{conclusion}`；不是组合 alpha 或生产启用。",
        "- 源 K7/R659A full 2x manifest `24ac4ccc15.json` 只读 replay 精确一致，新增正式回测 0。",
        "- 状态为 T-1 份额月度变化与过去 252 个日级观测的中位数；不是独立月度样本数。",
        "",
        "| 窗口 | h | high/low n | 条件累计差 | 控制后 high 日系数 | HAC p | horizon 块置换 p |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for window in base.WINDOWS:
        for horizon in base.HORIZONS:
            row = metrics["statistics"][window][str(horizon)]
            lines.append(
                f"| {window} | {horizon} | {row['conditional']['n_high']}/{row['conditional']['n_low']} "
                f"| {fmt(row['conditional']['raw_difference'])} "
                f"| {fmt((row['adjusted_hac'].get('coef') or {}).get('high'))} "
                f"| {fmt(row['hac']['p_value'])} | {fmt(row['permutation']['p_value'])} |"
            )
    lines.extend(
        [
            "",
            f"- train watch 支持：`{metrics['disposition']['train_supported_for_watch_only']}`；不执行 gate、订单或生产启用。",
            "- p 值只描述不确定性；月度重复值、历史 vintage 和固定当前成分偏差限制仍成立。",
            "- 只使用本地截止 2026-11-05 历史数据；validation/recent/full 不参与回选。",
            "",
        ]
    )
    return "\n".join(lines)


def run_and_publish() -> dict[str, Any]:
    binding = _verify_preregistration()
    replay = base._replay_baseline()
    dates, excess = base._daily_excess(replay["curve"], replay["benchmark"])
    macro, coverage = _load_macro(dates)
    statistical_macro = [{**row, "credit": row["etf_share"]} for row in macro]
    statistics = {
        window: {
            str(horizon): base.evaluate_condition(
                dates, excess, statistical_macro, horizon=horizon, start=start, end=end
            )
            for horizon in base.HORIZONS
        }
        for window, (start, end) in base.WINDOWS.items()
    }
    disposition = base._train_disposition(statistics)
    metrics = {
        "design": scientific_design(),
        "source": {
            "manifest": base._manifest_record(),
            "replay": {
                key: value
                for key, value in replay.items()
                if key not in {"curve", "benchmark"}
            },
            "daily_excess_sha256": base.canonical_sha256(
                [
                    [day.isoformat(), value]
                    for day, value in zip(dates, excess, strict=True)
                ]
            ),
            "daily_excess_sessions": len(dates),
        },
        "extension_data": _verify_preregistration()["preregistration"].parameters[
            "extension_data"
        ],
        "coverage_and_staleness": coverage,
        "statistics": statistics,
        "disposition": disposition,
        "standard_validation": base.standard_validation_receipt(),
    }
    result = base.ResearchResultEnvelope.model_validate(
        {
            "schema_version": 1,
            "research_id": RESEARCH_ID,
            "research_type": RESEARCH_TYPE,
            "runner": RUNNER,
            "runner_sha256": base.sha256(Path(__file__).resolve()),
            "preregistration_sha256": binding["preregistration_sha256"],
            "generated_at": base.datetime.now()
            .astimezone()
            .isoformat(timespec="seconds"),
            "conclusion": disposition["conclusion"],
            "gate_results": {
                "source_manifest_valid": True,
                "readonly_replay_exact": True,
                "new_formal_runs": 0,
                "selection_scope": "train_only",
                "train_supported_for_watch_only": disposition[
                    "train_supported_for_watch_only"
                ],
                "followup_authorized": False,
                "formal_evidence": None,
                "active_version": None,
            },
            "metrics": metrics,
            "source_result_hashes": [base.verify_sidecar(base.R659A_RESULT_PATH)],
            "formal_evidence": None,
            "known_limits": known_limits(),
            "negative_knowledge": []
            if disposition["train_supported_for_watch_only"]
            else [
                "ETF share state did not establish the frozen train-only conditional and controlled support; retain without reverse, threshold, or share-horizon suffix."
            ],
            "output_policy": base.output_policy(),
        }
    )
    published = base.publish_research_artifacts(
        ROOT / "data",
        preregistration_path=PREREG_PATH,
        result=result,
        markdown=_markdown(metrics, result.conclusion),
        operation="r666_etf_share_state_screen_published",
    )
    return {
        "research_id": RESEARCH_ID,
        "conclusion": result.conclusion,
        "disposition": disposition,
        "result_path": str(published.result_path.relative_to(ROOT)),
        "result_sha256": published.result_sha256,
        "markdown_sha256": published.markdown_sha256,
        "ledger_record_id": published.ledger_record_id,
        "new_formal_runs": 0,
        "output_policy": base.output_policy(),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--design-check", action="store_true")
    modes.add_argument("--freeze-preregistration", action="store_true")
    modes.add_argument("--preflight", action="store_true")
    modes.add_argument("--run-and-publish", action="store_true")
    args = parser.parse_args()
    if args.design_check:
        payload = _preregistration_payload()
        print(
            json.dumps(
                {
                    "research_id": RESEARCH_ID,
                    "design": scientific_design(),
                    "input_hashes": payload["input_hashes"],
                    "output_policy": base.output_policy(),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    elif args.freeze_preregistration:
        path = freeze_preregistration()
        print(
            json.dumps(
                {
                    "preregistration": str(path.relative_to(ROOT)),
                    "preregistration_sha256": base.verify_sidecar(path),
                },
                indent=2,
            )
        )
    elif args.preflight:
        binding = _verify_preregistration()
        replay = base._replay_baseline()
        dates, excess = base._daily_excess(replay["curve"], replay["benchmark"])
        print(
            json.dumps(
                {
                    "preregistration_sha256": binding["preregistration_sha256"],
                    "replay": {
                        key: value
                        for key, value in replay.items()
                        if key not in {"curve", "benchmark"}
                    },
                    "daily_excess_sessions": len(dates),
                    "daily_excess_sha256": base.canonical_sha256(
                        [
                            [str(day), value]
                            for day, value in zip(dates, excess, strict=True)
                        ]
                    ),
                    "output_policy": base.output_policy(),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        print(json.dumps(run_and_publish(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
