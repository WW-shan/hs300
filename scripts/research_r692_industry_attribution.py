#!/usr/bin/env python3
"""R692: industry P&L differences on fixed K7 training paths only."""

import argparse
import json
from collections import Counter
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

RESEARCH_ID = "R692"
RESEARCH_TYPE = "derived_analysis_only"
RUNNER = "scripts/research_r692_industry_attribution.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r692_industry_attribution_preregistration.json"
)
ROOT = Path(__file__).resolve().parents[1]
PREREG = ROOT / RESEARCH_PREREGISTRATION
DIR = ROOT / prior.RESEARCH_DIR
PLAN = "docs/research-audits/2026-12-14-r692-industry-attribution-plan.md"
SOURCES = {
    **prior.SOURCE_RESULTS,
    "R686": "r686_distance_to_high_60d_result.json",
    "R690": "r690_peer_accrual_improvement_result.json",
    "R691": "r691_peer_amount_resilience_result.json",
}
SEEN = ("R690", "R691")
LIMITS = [
    "已查看 R690 和 R691，二者只列示。其余十二轮共享控制与股票池，不能当作独立样本。",
    "固定当前 283 只，历史截止 2026-11-05。存在幸存者、行业重建和事后选择偏差。",
    "行业按原风险报告归组。金额为会计差异，不能分离股票、交易时点与仓位变化的因果贡献。",
    "仅解释原训练路径，不调参、不改变原选择和确认，不激活。",
]


def _pnl(profile):
    industry = profile["concentration_diagnostics"]["industry"]
    rows = industry["rows"]
    values = {item["key"]: prior._num(item["net_pnl"], "net_pnl") for item in rows}
    expected = prior._num(profile["total_return"], "total_return") * 1e6
    if (
        industry["industry_coverage"] != 1
        or len(values) != len(rows)
        or abs(sum(values.values()) - expected) > 0.1
    ):
        raise RuntimeError("Incomplete industry attribution")
    return values


def difference(control, candidate):
    a, b = _pnl(control), _pnl(candidate)
    return {k: round(b.get(k, 0) - a.get(k, 0), 2) for k in sorted(a.keys() | b.keys())}


def worst(delta):
    minimum = min(delta.values(), default=0)
    return sorted(k for k, v in delta.items() if v == minimum and v < 0)


def changed(a, b):
    return bool(a and b and set(a).isdisjoint(b))


def analyze(rid, control, reference):
    source = prior._load(DIR / SOURCES[rid])
    if source["research_id"] != rid:
        raise RuntimeError("Source identity changed")
    variant, runs = prior._candidate_runs(source, control)
    risk = source["metrics"]["risk_return"]
    deltas = {}
    for w in ["f1", "f2", "f3", "train"]:
        if (
            runs[control, w, "2x"]["manifest_sha256"]
            != reference[w, "2x"]["manifest_sha256"]
        ):
            raise RuntimeError("Control mismatch")
        group = risk["profiles" if w == "train" else "fold_profiles"]
        deltas[w] = difference(group[control][w]["2x"], group[variant][w]["2x"])
    folds = [deltas[f] for f, _ in prior.FOLD_YEARS]
    deltas["sum"] = {
        k: round(sum(row.get(k, 0) for row in folds), 2)
        for k in sorted(set().union(*folds))
    }
    train = worst(deltas["train"])
    return {
        "id": rid,
        "variant": variant,
        "seen": rid in SEEN,
        "delta_cny": deltas,
        "train_worst": train,
        "f3_changed": changed(worst(deltas["f3"]), train),
        "sum_changed": changed(worst(deltas["sum"]), train),
    }


def summarize(rows):
    earlier = [r for r in rows if r["id"] not in SEEN]
    if len(earlier) != 12 or {r["id"] for r in earlier} != set(SOURCES) - set(SEEN):
        raise RuntimeError("Earlier source set differs")
    n = sum(row["f3_changed"] for row in earlier)
    return {
        "f3_count": n,
        "supported": n > 6,
        "sum_count": sum(row["sum_changed"] for row in earlier),
        "train_frequency": dict(
            Counter(k for row in earlier for k in row["train_worst"])
        ),
    }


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
                "r687_helper": prior._sha(Path(prior.__file__)),
            },
            "question": "第三折与连续训练最大的负差是否集中在不同行业？",
            "hypothesis": "前十二轮中超过六轮的两个最大负差行业集合非空且不相交。",
            "data_source": "frozen project training P&L only",
            "parameters": {
                "sources": files,
                "seen_excluded": list(SEEN),
                "plan": PLAN,
                "comparison": "2x f3 vs train, secondary sum of three cash-reset fold differences vs train, CNY; all tied minima retained",
                "standard_validation": existing["parameters"]["standard_validation"],
            },
            "sample": {
                "source_count": len(SOURCES),
                "source_ids": list(SOURCES),
                "train_end": "2024-12-31",
                "fixed_published_results": True,
            },
            "falsification_checks": [
                "六轮或更少时否定假设。",
                "各路径行业合计与总收益折算金额须在 0.10 元内一致。",
                "禁止重选和晋升。",
            ],
        }
    )


def report(rows, summary):
    verdict = "支持" if summary["supported"] else "不支持"
    lines = [
        "# R692 训练期行业损益差异",
        "",
        f"此前十二轮有 {summary['f3_count']} 轮第三折与连续训练最大负差行业不同，{verdict}超过半数的假设。改用三个独立折的金额合计后有 {summary['sum_count']} 轮不同。",
        "",
        "连续训练最大负差行业出现次数为"
        + "、".join(
            f"{k} {n} 次" for k, n in sorted(summary["train_frequency"].items())
        )
        + "。",
        "",
        "以下为候选减 K7 最大负差的行业和净额，单位为元。每折起始 100 万元，独立折金额之和不代表复合收益。第三折仅覆盖 2024 年，连续训练还包含 2022 和 2023 年。末两行不计入统计。",
        "",
        "| 研究 | 第三折 | 独立三折合计 | 连续训练 |",
        "|---|---:|---:|---:|",
    ]
    for row in rows:
        cells = []
        for key in ("f3", "sum", "train"):
            amounts = row["delta_cny"][key]
            cells.append(
                "、".join(f"{k} {amounts[k]:,.2f}" for k in worst(amounts)) or "无负差"
            )
        lines.append("| " + " | ".join([row["id"], *cells]) + " |")
    return "\n".join([*lines, "", *["- " + v for v in LIMITS], ""])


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
            raise RuntimeError("R692 design drift")
    if not args.run:
        print({"source_count": len(SOURCES), "frozen": PREREG.exists()})
        return
    digest = prior._sidecar(PREREG)
    original = prior._load(DIR / prior.CONTROL_RESULT)
    control = original["metrics"]["design"]["control_variant"]
    reference = prior._control_reference(original, control)
    rows = [analyze(rid, control, reference) for rid in SOURCES]
    summary = summarize(rows)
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
            "negative_knowledge": ["不依据单轮最大行业差额删样或改权。"],
        }
    )
    pub = publish_research_artifacts(
        ROOT / "data",
        preregistration_path=PREREG,
        result=result,
        markdown=report(rows, summary),
        operation="r692_industry_attribution_published",
    )
    print(
        json.dumps(
            [summary, pub.ledger_record_id, pub.result_sha256], ensure_ascii=False
        )
    )


if __name__ == "__main__":
    main()
