#!/usr/bin/env python3
"""R592: R591 official-HS300 benchmark completion retest.

R592 is a diagnostic rerun of R591's frozen extended-recent design after the
official 000300.SH index series was synchronized through 2026-12-02.  It
imports R591 and reuses its panel, benchmark, portfolio, metric, and gate
helpers; it does not call R591.run_study or modify R591.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

from app.factor_research.research_contract import (  # noqa: E402
    ResearchPreregistration,
    ResearchResultEnvelope,
    publish_research_artifacts,
)

RESEARCH_ID = "R592"
RESEARCH_TYPE = "diagnostic_simulation"
RUNNER = "scripts/research_r592_r578_extended_recent_official_benchmark.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r592_r578_extended_recent_official_benchmark_preregistration.json"
)

DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = RESEARCH / "r592_r578_extended_recent_official_benchmark_result.json"
MARKDOWN = RESEARCH / "r592_r578_extended_recent_official_benchmark_result.md"

R591_RUNNER = ROOT / "scripts" / "research_r591_r578_extended_recent_portfolio_retest.py"
R591_PREREG = RESEARCH / "r591_r578_extended_recent_portfolio_retest_preregistration.json"
R591_RESULT = RESEARCH / "r591_r578_extended_recent_portfolio_retest_result.json"
KLINE_INDEX = DATA / "kline_index_daily"
R578_RESULT = RESEARCH / "r578_macro_gated_portfolio_result.json"
R578_PREREG = RESEARCH / "r578_macro_gated_portfolio_preregistration.json"
R578_RUNNER = ROOT / "scripts" / "research_r578_macro_gated_portfolio.py"
R588_RESULT = RESEARCH / "r588_r577a_window_extension_retest_result.json"
R588_PREREG = RESEARCH / "r588_r577a_window_extension_retest_preregistration.json"
R588_RUNNER = ROOT / "scripts" / "research_r588_r577a_window_extension_retest.py"
R576_RESULT = RESEARCH / "r576_macro_conditional_ic_result.json"
R577_RESULT = RESEARCH / "r577_macro_conditional_confirmation_result.json"
R577A_RESULT = RESEARCH / "r577a_pair_level_gate_amendment_result.json"
V3_TIMESERIES = DATA / "ext_data" / "alt_hs300_v3_2026_12_02" / "timeseries"
KLINE = DATA / "kline_daily_enriched"
CURRENT_MEMBERS = DATA / "hs300" / "current_members.json"

EXPECTED_R591_PREREG = "afdafb3d9f224618d7d532bae6a8cad4dc26ad5a60b42d59bec513b674e78675"
EXPECTED_R591_RESULT = "d2422470a7dd725c8220e5200cc22c8e69524f9663b5ceea428fed958f5c264d"
EXPECTED_R591_RUNNER = "09c42363566887b609a1758aade335460ff3b93015ebe3390c3f297500082360"
EXPECTED_EXTENDED_END = "2026-12-02"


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


R591 = _load_module("research_r591_r578_extended_recent_portfolio_retest")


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
    sidecar = path.with_name(path.name + ".sha256")
    if not path.is_file() or not sidecar.is_file():
        raise FileNotFoundError(path)
    parts = sidecar.read_text(encoding="ascii").strip().split()
    if len(parts) != 2 or parts[1] != path.name or parts[0] != sha256(path):
        raise RuntimeError(f"invalid sidecar: {path}")
    return parts[0]


def _write_immutable(path: Path, raw: bytes) -> None:
    if path.exists() or path.with_name(path.name + ".sha256").exists():
        raise FileExistsError(f"immutable artifact exists: {path}")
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


def _r591_source_hashes() -> dict[str, str]:
    hashes = {
        "r591_preregistration": verify_sidecar(R591_PREREG),
        "r591_result": verify_sidecar(R591_RESULT),
        "r591_runner": sha256(R591_RUNNER),
    }
    if hashes["r591_preregistration"] != EXPECTED_R591_PREREG:
        raise RuntimeError(f"R591 preregistration changed: {hashes['r591_preregistration']}")
    if hashes["r591_result"] != EXPECTED_R591_RESULT:
        raise RuntimeError(f"R591 result changed: {hashes['r591_result']}")
    if hashes["r591_runner"] != EXPECTED_R591_RUNNER:
        raise RuntimeError(f"R591 runner changed: {hashes['r591_runner']}")
    return hashes


def _input_hashes() -> dict[str, str]:
    hashes = {f"r591_input_{name}": value for name, value in R591._input_hashes().items()}
    hashes.update(_r591_source_hashes())
    hashes["v3_timeseries"] = _tree_hash(V3_TIMESERIES)
    hashes["kline_daily_enriched"] = _tree_hash(KLINE)
    hashes["kline_index_daily"] = _tree_hash(KLINE_INDEX)
    return hashes


def scientific_design() -> dict[str, Any]:
    r591_design = R591.scientific_design()
    return {
        "question": (
            "Does R578's conditional_equal extended recent portfolio keep "
            "positive official 000300.SH excess annual return and excess Sharpe "
            "after the official index is synchronized through 2026-12-02?"
        ),
        "hypothesis": (
            "R591 could not answer the official benchmark gate because the index "
            "ended at 2026-11-20. With the official index now covering 2026-12-02, "
            "the same frozen extended-recent design will determine whether the "
            "official excess gate passes."
        ),
        "research_type": RESEARCH_TYPE,
        "source_research_ids": ["R578", "R588", "R591"],
        "r592_relationship": (
            "R592 is the official-benchmark completion retest of R591; the design "
            "is exactly R591's frozen extended-recent design, with the only data "
            "change being that 000300.SH now covers 2026-12-02."
        ),
        "source_r591": {
            "preregistration_sha256": EXPECTED_R591_PREREG,
            "result_sha256": EXPECTED_R591_RESULT,
            "runner_sha256": EXPECTED_R591_RUNNER,
            "prior_conclusion": "data_gap",
        },
        "primary_variant": "conditional_equal",
        "score_field": "score",
        "sizing": "equal",
        "costs": ["2x", "3x"],
        "windows": {
            "train_start": str(R591.TRAIN_START),
            "train_end": str(R591.TRAIN_END),
            "validation_start": str(R591.VALIDATION_START),
            "validation_end": str(R591.VALIDATION_END),
            "recent_start": str(R591.RECENT_START),
            "original_end": str(R591.ORIGINAL_END),
            "extended_end": str(R591.EXTENDED_END),
            "expected_incremental_sessions": R591.EXPECTED_EXTENSION_SESSIONS,
        },
        "membership_extension": {
            "source": str(CURRENT_MEMBERS.relative_to(ROOT)),
            "source_as_of": "2026-12-04",
            "extension_is_pit": False,
            "policy": "same non-PIT current-members extension as R591/R588; not used for selection",
        },
        "benchmark_requirement": {
            "id": "000300.SH",
            "required_end": EXPECTED_EXTENDED_END,
            "coverage_source": "standard index_sync pipeline; data/kline_index_daily",
            "data_gap_policy": (
                "If 000300.SH does not cover 2026-12-02, publish data_gap; "
                "equal-weight HS300 cannot substitute for the official gate."
            ),
        },
        "gates": {
            "extended_recent_excess_hs300_annual_positive": True,
            "extended_recent_excess_sharpe_positive": True,
            "official_hs300_covers_extended_end_required": True,
            "r578_excess_sharpe_min": R591.R578_EXCESS_SHARPE_MIN,
            "r578_excess_sharpe_min_is_reference_only": True,
            "conclusion_map": {
                "pass": "diagnostic_only",
                "fail": "rejected",
                "missing_official_index": "data_gap",
            },
            "known_limits": [
                "R592 is a diagnostic portfolio simulation, not project_formal evidence.",
                "R592 is the official-benchmark completion retest of R591, not an independent sample.",
                "The membership extension after 2026-11-05 remains non-PIT current_members.json as_of 2026-12-04.",
                "A missing official 000300.SH extended-end coverage produces data_gap, not a substitute benchmark.",
            ],
        },
        "metric_definitions": r591_design.get("metric_definitions", {}),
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
                "reason": "R578/R591 construction, windows, costs, and gates are frozen",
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
        "data_source": "project_r591_extended_recent_design_with_official_000300_sh",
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
            "R591 preregistration, result, and runner hashes match the pinned values",
            "R592 design is R591's frozen design; only official 000300.SH coverage changed",
            "official 000300.SH covers 2026-12-02; otherwise conclusion is data_gap",
            "membership extension remains non-PIT current_members.json as_of 2026-12-04",
            "R578 conditional_equal, score, equal sizing, open_t+1, and no leverage are unchanged",
            "2x and 3x costs are reported; no 5x or production output",
            "R578/R588/R589/R590/R591 and R577A/R526 files are not modified",
            "no active version, orders, paper target, or production enablement",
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
        raise RuntimeError("R592 runner hash changed")
    for name, expected in _input_hashes().items():
        if prereg["input_hashes"].get(name) != expected:
            raise RuntimeError(f"R592 input changed: {name}")
    if prereg["parameters"]["source_r591"]["result_sha256"] != EXPECTED_R591_RESULT:
        raise RuntimeError("R592 source R591 binding changed")
    return verify_sidecar(PREREG)


def _build_payload(root: Path = ROOT) -> dict[str, Any]:
    _verify_binding(root)
    # R591._build_extended_panel is the frozen panel construction
    # (R578 conditional_equal + R588 current-members extension).
    panel, candidate_panel, coverage, membership_evidence = R591._build_extended_panel(root)
    r578_source = R591._load_r578_source()
    reference = R591._r578_reference(r578_source)
    runtime = R591.R542.load_runtime(root)
    p5 = runtime["p5"]
    service = p5.portfolio._service()
    hs300, benchmark_coverage = R591._load_hs300_returns(service)
    equal_weight = R591.R554._load_equal_weight_returns(candidate_panel)
    prepared = R591.R578._prepare(
        runtime, service, panel, R591.RECENT_START, R591.EXTENDED_END
    )
    extended_runs: dict[str, dict[str, Any]] = {}
    for cost in R591.COSTS:
        run = R591.R578._run_window(
            runtime,
            service,
            prepared,
            score_field="score",
            sizing="equal",
            start=R591.RECENT_START,
            end=R591.EXTENDED_END,
            cost_label=cost,
            label=f"r592_extended_recent_{cost}",
        )
        extended_runs[cost] = R591._extended_metrics(
            run, hs300, equal_weight, benchmark_coverage
        )
    gate = R591._gate(extended_runs, reference, benchmark_coverage)
    conclusion = (
        "data_gap"
        if gate["data_gap"]
        else "diagnostic_only"
        if gate["pass"]
        else "rejected"
    )
    comparison_to_r578 = {
        cost: {
            "extended_recent_excess_hs300_annual": extended_runs[cost]["excess_hs300_annual"],
            "r578_original_recent_excess_hs300_annual": reference["costs"][cost]["excess_hs300_annual"],
            "delta_excess_hs300_annual": (
                round(
                    extended_runs[cost]["excess_hs300_annual"]
                    - reference["costs"][cost]["excess_hs300_annual"],
                    8,
                )
                if extended_runs[cost]["excess_hs300_annual"] is not None
                else None
            ),
            "extended_recent_excess_sharpe": extended_runs[cost]["excess_sharpe"],
            "r578_original_recent_excess_sharpe_proxy": reference["costs"][cost]["excess_sharpe_recent_proxy"],
            "delta_excess_sharpe": (
                round(
                    extended_runs[cost]["excess_sharpe"]
                    - reference["costs"][cost]["excess_sharpe_recent_proxy"],
                    8,
                )
                if extended_runs[cost]["excess_sharpe"] is not None
                and reference["costs"][cost]["excess_sharpe_recent_proxy"] is not None
                else None
            ),
            "extended_recent_strategy_return": extended_runs[cost]["strategy_return"],
            "r578_original_recent_strategy_return": reference["costs"][cost]["strategy_return"],
            "delta_strategy_return": round(
                extended_runs[cost]["strategy_return"]
                - reference["costs"][cost]["strategy_return"],
                8,
            ),
            "extended_recent_max_drawdown": extended_runs[cost]["max_drawdown"],
            "r578_original_recent_max_drawdown": reference["costs"][cost]["max_drawdown"],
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
        for cost in R591.COSTS
    }
    r591_payload = json.loads(R591_RESULT.read_text(encoding="utf-8"))
    r591_gate = r591_payload.get("gate_results") or {}
    known_limits = [
        *R591._known_limits(),
        "R592 is the official-benchmark completion retest of R591, not an independent new research sample.",
        "The only intended data change relative to R591 is that official 000300.SH now covers 2026-12-02 through 2026-12-04.",
        "R591's prior data_gap was caused by official HS300 index coverage ending 2026-11-20; R592 resolves only that benchmark-coverage issue.",
        "The membership extension remains non-PIT current_members.json as_of 2026-12-04 and is not used for selection.",
        "R592 remains diagnostic simulation; a passing gate maps to diagnostic_only, not project_formal or production.",
    ]
    negative_knowledge = []
    if gate["data_gap"]:
        negative_knowledge.append(
            f"Official 000300.SH still does not cover the extended end: {benchmark_coverage}"
        )
    if not gate["pass"] and not gate["data_gap"]:
        negative_knowledge.extend(
            f"{cost}: official excess annual={extended_runs[cost]['excess_hs300_annual']}, "
            f"excess_sharpe={extended_runs[cost]['excess_sharpe']}"
            for cost in R591.COSTS
        )
    negative_knowledge.append(
        "R592 does not repair the non-PIT membership extension or convert the "
        "extended window into independent out-of-sample evidence."
    )
    standard_validation = R591._standard_validation_receipt()
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "conclusion": conclusion,
        "gate_results": {
            **gate,
            "contract_conclusion": conclusion,
            "source_r591_result": EXPECTED_R591_RESULT,
            "source_r591_prior_conclusion": r591_gate.get("contract_conclusion"),
            "official_benchmark_completion": not gate["data_gap"],
        },
        "metrics": {
            "design": scientific_design(),
            "source_r591": {
                "preregistration_sha256": EXPECTED_R591_PREREG,
                "result_sha256": EXPECTED_R591_RESULT,
                "runner_sha256": EXPECTED_R591_RUNNER,
                "prior_conclusion": r591_payload.get("conclusion"),
                "prior_benchmark_coverage": r591_payload.get("gate_results", {}).get("benchmark_coverage"),
            },
            "source_r578": {
                "result_sha256": sha256(R578_RESULT),
                "preregistration_sha256": sha256(R578_PREREG),
                "runner_sha256": sha256(R578_RUNNER),
                "reference": reference,
            },
            "membership_extension": membership_evidence,
            "benchmark_coverage": benchmark_coverage,
            "coverage": coverage,
            "extended_recent": extended_runs,
            "comparison_to_r578": comparison_to_r578,
            "incremental_window": {
                cost: extended_runs[cost]["incremental"] for cost in R591.COSTS
            },
            "gate": gate,
            "standard_validation": standard_validation,
            "known_limits": known_limits,
            "output_policy": scientific_design()["output_policy"],
        },
        "source_result_hashes": [
            EXPECTED_R591_RESULT,
            sha256(R578_RESULT),
            sha256(R588_RESULT),
            sha256(R576_RESULT),
            sha256(R577_RESULT),
            sha256(R577A_RESULT),
            _tree_hash(V3_TIMESERIES),
            _tree_hash(KLINE),
            _tree_hash(KLINE_INDEX),
            sha256(CURRENT_MEMBERS),
        ],
        "formal_evidence": None,
        "known_limits": known_limits,
        "negative_knowledge": negative_knowledge,
        "output_policy": scientific_design()["output_policy"],
    }


def render_markdown(payload: dict[str, Any]) -> str:
    metrics = payload["metrics"]
    extended = metrics["extended_recent"]
    gate = metrics["gate"]
    coverage = metrics["benchmark_coverage"]
    lines = [
        "# R592 R578 extended recent 官方 HS300 benchmark 补齐复测",
        "",
        "> research_type=`diagnostic_simulation`；R592 是 R591 的官方 benchmark 补齐重测，不是独立新研究。",
        "",
        "## 结论",
        "",
        f"- 合同结论：`{payload['conclusion']}`",
        f"- gate status：`{gate['status']}`；data_gap=`{gate['data_gap']}`；primary pass=`{gate['primary_pass']}`；stress pass=`{gate['stress_pass']}`",
        f"- 官方 000300.SH：start=`{coverage.get('start')}`，end=`{coverage.get('end')}`，required_end=`{coverage.get('required_end')}`，covers=`{coverage.get('covers_extended_end')}`",
        "",
        "## Extended recent 结果",
        "",
        "| cost | strategy return | official HS300 return | official excess total | official excess annual | official excess_sharpe | max drawdown | trades | observations |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for cost in R591.COSTS:
        row = extended[cost]
        lines.append(
            f"| {cost} | {row['strategy_return']:+.6f} | "
            f"{row['hs300_return'] if row['hs300_return'] is not None else 'NA'} | "
            f"{row['excess_hs300_total'] if row['excess_hs300_total'] is not None else 'NA'} | "
            f"{row['excess_hs300_annual'] if row['excess_hs300_annual'] is not None else 'NA'} | "
            f"{row['excess_sharpe'] if row['excess_sharpe'] is not None else 'NA'} | "
            f"{row['max_drawdown']} | {row['trade_count']} | {row['returns_observations']} |"
        )
    lines += [
        "",
        "## 与 R578 原 recent 对比",
        "",
        "| cost | R578 original strategy return | R578 original excess annual | R578 original excess_sharpe proxy | extended excess annual delta | extended excess_sharpe delta |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for cost in R591.COSTS:
        row = metrics["comparison_to_r578"][cost]
        lines.append(
            f"| {cost} | {row['r578_original_recent_strategy_return']:+.6f} | "
            f"{row['r578_original_recent_excess_hs300_annual']:+.6f} | "
            f"{row['r578_original_recent_excess_sharpe_proxy']} | "
            f"{row['delta_excess_hs300_annual']} | {row['delta_excess_sharpe']} |"
        )
    lines += [
        "",
        "## 11-06..12-02 增量窗口（官方 HS300）",
        "",
        "| cost | observations | daily excess mean | annualized mean | daily excess sharpe | cumulative excess |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for cost in R591.COSTS:
        inc = metrics["incremental_window"][cost]["official_hs300"]
        lines.append(
            f"| {cost} | {inc['observations']} | {inc['daily_excess_hs300_mean']} | "
            f"{inc['daily_excess_hs300_annualized_mean']} | {inc['daily_excess_hs300_sharpe']} | "
            f"{inc['daily_excess_hs300_cumulative']} |"
        )
    lines += [
        "",
        "## 边界",
        "",
        *[f"- {item}" for item in payload["known_limits"]],
        "",
    ]
    return "\n".join(lines)


def publish_result(payload: dict[str, Any]) -> dict[str, Any]:
    result = ResearchResultEnvelope.model_validate(
        {
            "schema_version": 1,
            "research_id": RESEARCH_ID,
            "research_type": RESEARCH_TYPE,
            "runner": RUNNER,
            "runner_sha256": sha256(Path(__file__).resolve()),
            "preregistration_sha256": verify_sidecar(PREREG),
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
        result=result,
        markdown=render_markdown(payload),
        operation="r592_r578_extended_recent_official_benchmark_published",
    ).__dict__


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    args = parser.parse_args()
    if args.freeze_preregistration:
        path = freeze_preregistration(ROOT)
        print(json.dumps({"preregistration": str(path.relative_to(ROOT)), "preregistration_sha256": verify_sidecar(path)}))
        return 0
    if args.preflight:
        design = scientific_design()
        design["preregistration_sha256"] = verify_sidecar(PREREG)
        design["preregistration_bound"] = _verify_binding(ROOT)
        print(json.dumps(design, ensure_ascii=False, indent=2, sort_keys=True))
        return 0
    if RESULT.exists() or MARKDOWN.exists():
        raise FileExistsError("R592 result already exists")
    payload = _build_payload(ROOT)
    published = publish_result(payload)
    print(
        json.dumps(
            {
                "research_id": RESEARCH_ID,
                "preregistration_sha256": verify_sidecar(PREREG),
                "result_sha256": published["result_sha256"],
                "ledger_record_id": published["ledger_record_id"],
                "conclusion": payload["conclusion"],
                "gate": {
                    "status": payload["gate_results"]["status"],
                    "primary_pass": payload["gate_results"]["primary_pass"],
                    "stress_pass": payload["gate_results"]["stress_pass"],
                },
                "benchmark_coverage": payload["metrics"]["benchmark_coverage"],
                "per_cost": {
                    cost: {
                        "strategy_return": payload["metrics"]["extended_recent"][cost]["strategy_return"],
                        "excess_hs300": payload["metrics"]["extended_recent"][cost]["excess_hs300_total"],
                        "excess_hs300_annual": payload["metrics"]["extended_recent"][cost]["excess_hs300_annual"],
                        "excess_sharpe": payload["metrics"]["extended_recent"][cost]["excess_sharpe"],
                    }
                    for cost in R591.COSTS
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
