#!/usr/bin/env python3
"""R695: window reset sensitivity of frozen K7 increments."""

import argparse
import json
from decimal import Decimal
from math import prod
import research_r692_industry_attribution as industry
from datetime import datetime
from pathlib import Path

import research_r687_fold_path_attribution as prior
from app.factor_research.locking import (
    FileLock,
    atomic_write_json,
    atomic_write_sidecar,
)
from app.factor_research.research_contract import (
    ResearchPreregistration,
    ResearchResultEnvelope,
    publish_research_artifacts,
)
from app.factor_research.standard_validation import build_standard_validation_receipt

RESEARCH_ID = "R695"
RESEARCH_TYPE = "derived_analysis_only"
RUNNER = "scripts/research_r695_window_reset.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r695_window_reset_preregistration.json"
)
ROOT = Path(__file__).resolve().parents[1]
PREREG = ROOT / RESEARCH_PREREGISTRATION
DIR = ROOT / prior.RESEARCH_DIR
PLAN = "docs/research-audits/2026-12-14-r695-window-reset-plan.md"
SOURCES = {**industry.SOURCES, "R694": "r694_peer_rally_participation_result.json"}
SEEN = (*industry.SEEN, "R694")
WINDOWS = ("full", "train", "validation", "recent")
YEARS = tuple(str(y) for y in range(2022, 2027))
LIMITS = [
    "事后描述，共用控制且样本重叠。最后三轮已查看分窗结果，单列且不计入比例。",
    "分窗均以 100 万元现金启动。连乘仅近似按比例复投，资金规模、取整、跨窗持仓、期末结算、费用和后续机会都可能改变。",
    "固定当前 283 只，历史截止 2026-11-05。存在幸存者、行业和财务重建及选择偏差。",
    "不按全期或分窗差额重新选参、晋升或激活。5x 无完整独立窗口。",
]


def contrast(candidate, control):
    def wealth(values):
        full, train, validation, recent = (
            Decimal(str(prior._num(v, "total_return"))) for v in values
        )
        return 1 + full, prod(1 + x for x in (train, validation, recent))

    a, b = wealth(candidate)
    c, d = wealth(control)
    delta, reset = (a - c) * 100, (b - d) * 100
    return {
        "continuous_pp": float(delta),
        "reset_pp": float(reset),
        "gap_pp": float(delta - reset),
        "positive": delta > 0,
        "retained": delta > 0 and reset > 0,
    }


def analyze(rid, control, reference):
    source = prior._load(DIR / SOURCES[rid])
    if source["research_id"] != rid:
        raise RuntimeError("Source identity changed")
    variant, runs = prior._candidate_runs(source, control)
    profiles = source["metrics"]["risk_return"]["profiles"]
    out = []
    for cost in ("2x", "3x"):
        totals = {}
        yearly = {}
        for key in (variant, control):
            totals[key] = []
            for w in WINDOWS:
                run = runs[key, w, cost]
                profile = profiles[key][w][cost]
                if (
                    key == control
                    and run["manifest_sha256"] != reference[w, cost]["manifest_sha256"]
                ):
                    raise RuntimeError("Control mismatch")
                if (
                    profile["curve_sha256"]
                    != run["metrics"]["comparison"]["curve_sha256"]
                ):
                    raise RuntimeError("Profile mismatch")
                totals[key].append(profile["total_return"])
            yearly[key] = prior._yearly(runs[key, "full", cost], YEARS, key)
        out.append(
            {
                "id": rid,
                "variant": variant,
                "cost": cost,
                "seen": rid in SEEN,
                **contrast(totals[variant], totals[control]),
                "yearly_pp": {
                    y: prior._delta_pp(yearly[variant][y], yearly[control][y], y)
                    for y in YEARS
                },
            }
        )
    return out


def summarize(rows):
    if len(rows) != len(SOURCES) or {r["id"] for r in rows} != set(SOURCES):
        raise RuntimeError("Source set differs")
    positive = [r for r in rows if r["id"] not in SEEN and r["positive"]]
    n = len(positive)
    kept = sum(r["retained"] for r in positive)
    return {"n": n, "kept": kept, "supported": 2 * kept > n if n else None}


def design():
    files = {
        **SOURCES,
        "R673A": prior.CONTROL_RESULT,
        "R683_amendment": prior.AMENDMENT,
    }
    hashes = {key: prior._sidecar(DIR / name) for key, name in files.items()}
    existing = prior.preregistration_payload()
    return ResearchPreregistration.model_validate(
        {
            **existing,
            "research_id": RESEARCH_ID,
            "research_type": RESEARCH_TYPE,
            "runner": RUNNER,
            "runner_sha256": prior._sha(ROOT / RUNNER),
            "input_hashes": {
                **hashes,
                "plan": prior._sha(ROOT / PLAN),
                "test": prior._sha(
                    ROOT / "backend/tests" / ("test_" + Path(RUNNER).name)
                ),
                "r692_helper": prior._sha(Path(industry.__file__)),
                "r687_helper": prior._sha(Path(prior.__file__)),
            },
            "question": "全期领先的候选在分窗重启后能否保留增量？",
            "hypothesis": "早期十二组中全期累计收益领先 K7 的候选超过一半重启后仍领先。",
            "data_source": "frozen project risk profiles and annual comparisons",
            "parameters": {
                "sources": files,
                "seen_excluded": list(SEEN),
                "plan": PLAN,
                "comparison": "2x primary, 3x sensitivity. Full cumulative delta vs difference of compounded train, validation and recent wealth. Annual deltas for description only.",
                "standard_validation": existing["parameters"]["standard_validation"],
            },
            "gates": {
                **existing["gates"],
                "new_returns_computed": True,
                "derived_from_published_returns_only": True,
            },
            "sample": {
                "source_count": len(SOURCES),
                "source_ids": list(SOURCES),
                "end": "2026-11-05",
                "train_end": "2024-12-31",
                "fixed_published_results": True,
            },
            "falsification_checks": [
                "保留增量的比例不超过一半时不支持，分母为零不可检验。",
                "分别复合两侧的净值倍数，按未舍入差额判定。",
                "禁止重选和晋升。",
            ],
        }
    )


def report(rows, summary):
    lines = [
        "# R695 分窗重启对全期收益增量的影响",
        "",
        "早期十二组中，统计全期严格领先 K7、分窗重启后仍领先的比例。2x 为主，3x 为敏感性。",
        "",
    ]
    for cost, v in summary.items():
        verdict = {True: "支持", False: "不支持", None: "无法检验"}[v["supported"]]
        lines.append(
            f"- {cost} 全期领先 {v['n']} 组，仍领先 {v['kept']} 组，{verdict}超过半数的假设。"
        )
    lines += [
        "",
        "单位为百分点，候选减 K7。重启列分别连乘训练、验证、近期三个独立窗口的净值倍数再作差。差距为连续减重启。分年列取连续路径区间收益差，首尾年为部分年度。",
    ]
    for cost in summary:
        lines += [
            "",
            f"## {cost}",
            "",
            "| 研究 | 连续 | 重启 | 差距 | 2022 | 2023 | 2024 | 2025 | 2026 |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
        for r in rows:
            if r["cost"] == cost:
                vals = [
                    r["continuous_pp"],
                    r["reset_pp"],
                    r["gap_pp"],
                    *r["yearly_pp"].values(),
                ]
                lines.append(
                    "| "
                    + r["id"]
                    + " | "
                    + " | ".join(f"{x:+.4f}" for x in vals)
                    + " |"
                )
    return "\n".join([*lines, "", *["- " + x for x in LIMITS], ""])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    for name in ["design-check", "freeze-preregistration", "run"]:
        group.add_argument("--" + name, action="store_true")
    args = parser.parse_args()
    plan = design().model_dump(mode="json")
    if args.freeze_preregistration:
        with FileLock(ROOT / "data/factor_research/.write.lock"):
            if PREREG.exists() or Path(str(PREREG) + ".sha256").exists():
                raise FileExistsError(PREREG)
            atomic_write_json(PREREG, plan)
            atomic_write_sidecar(PREREG)
    if PREREG.exists():
        frozen = prior._load(PREREG)
        if {**plan, "created_at": frozen["created_at"]} != frozen:
            raise RuntimeError("R695 design drift")
    if not args.run:
        print({"source_count": len(SOURCES), "frozen": PREREG.exists()})
        return
    digest = prior._sidecar(PREREG)
    original = prior._load(DIR / prior.CONTROL_RESULT)
    control = original["metrics"]["design"]["control_variant"]
    reference = prior._control_reference(original, control)
    rows = [row for rid in SOURCES for row in analyze(rid, control, reference)]
    summary = {
        cost: summarize([r for r in rows if r["cost"] == cost]) for cost in ("2x", "3x")
    }
    validation = plan["parameters"]["standard_validation"]
    result = ResearchResultEnvelope.model_validate(
        {
            **{
                k: plan[k]
                for k in (
                    "schema_version",
                    "research_id",
                    "research_type",
                    "runner",
                    "runner_sha256",
                    "output_policy",
                )
            },
            "preregistration_sha256": digest,
            "generated_at": datetime.now().astimezone(),
            "conclusion": "diagnostic_only",
            "gate_results": plan["gates"],
            "metrics": {
                "rounds": rows,
                "summary": summary,
                "standard_validation": build_standard_validation_receipt(
                    validation["gbm"], validation["parameter_mc"], artifacts=[]
                ),
            },
            "source_result_hashes": [
                plan["input_hashes"][k] for k in plan["parameters"]["sources"]
            ],
            "known_limits": LIMITS,
            "negative_knowledge": ["不把连续与重启差额全部解释为跨窗持仓收益。"],
        }
    )
    pub = publish_research_artifacts(
        ROOT / "data",
        preregistration_path=PREREG,
        result=result,
        markdown=report(rows, summary),
        operation="r695_window_reset_published",
    )
    print(
        json.dumps(
            [summary, pub.ledger_record_id, pub.result_sha256], ensure_ascii=False
        )
    )


if __name__ == "__main__":
    main()
