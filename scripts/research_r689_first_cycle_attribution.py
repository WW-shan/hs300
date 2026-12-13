#!/usr/bin/env python3
"""R689: first sixty entry sessions in six frozen R673A and R683 paths."""

from __future__ import annotations

import argparse
import json
import math
import multiprocessing
import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT / "scripts", ROOT / "backend"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import research_r688_trade_attribution as prior  # noqa: E402

RESEARCH_ID = "R689"
RESEARCH_TYPE = "attribution"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r689_first_cycle_attribution_preregistration.json"
)
RUNNER = "scripts/research_r689_first_cycle_attribution.py"
PLAN = "docs/research-audits/2026-12-14-r689-first-cycle-plan.md"
SOURCES = ("R673A", "R683")
FOLDS = {"2023": "f2", "2024": "f3"}
WINDOWS = ("train", *FOLDS.values())
FIRST = 60


def _check_amount(actual, expected):
    if not math.isclose(actual, expected, rel_tol=0, abs_tol=1e-6):
        raise RuntimeError("R689 accounting mismatch")


def _sessions(path, year):
    days = [d for d in path["dates"] if d[:4] == year]
    if len(days) <= FIRST or days != sorted(set(days)):
        raise RuntimeError("R689 incomplete or unordered calendar")
    return days


def path_components(train, fold, year):
    days = _sessions(train, year)
    if days != _sessions(fold, year):
        raise RuntimeError("R689 train and fold calendars differ")
    cutoff = days[FIRST - 1]
    new = [t for t in train["trades"] if t["entry_date"][:4] == year]
    carry = [
        t for t in train["trades"] if t["entry_date"][:4] < year <= t["exit_date"][:4]
    ]
    if any(t["exit_date"][:4] != year for t in carry + fold["trades"]):
        raise RuntimeError("R689 unresolved carry or fold position")
    if any(t["entry_date"] not in days for t in new + fold["trades"]):
        raise RuntimeError("R689 entry absent from calendar")
    if any(t["entry_date"] <= cutoff and t["exit_date"][:4] != year for t in new):
        raise RuntimeError("R689 first-cycle position still open at year end")
    matched = prior.r669.align_trade_sets(fold["trades"], new)
    if matched["status"] != "aligned":
        raise RuntimeError("R689 ambiguous entry keys")
    continuous, separate = train["annual"][year], fold["annual"][year]
    opening = continuous["opening"]
    capital = separate["opening"]
    if not (opening > 0 and capital > 0):
        raise RuntimeError("R689 invalid opening equity")
    # R688 records changes in open PnL. Restore the balance before assigning it to a cohort.
    prior_mark = math.fsum(
        a["mark_change"] for y, a in train["annual"].items() if y < year
    )
    closing_mark = round(prior_mark + continuous["mark_change"], 2)
    carry_realized = math.fsum(t["pnl_amount"] for t in carry)
    carry_net = carry_realized - prior_mark
    components = {
        "carry": 100 * carry_net / opening,
        "closing_mark": 100 * closing_mark / opening,
    }
    groups = {}
    for kind, left, right in (
        (
            "common",
            [a for a, _ in matched["common"]],
            [b for _, b in matched["common"]],
        ),
        ("unique", matched["removed"], matched["added"]),
    ):
        for period in ("first", "later"):
            key = f"{period}_{kind}"
            group = {}
            for side, trades in (("fold", left), ("continuous", right)):
                entries = [
                    t
                    for t in trades
                    if (t["entry_date"] <= cutoff) == (period == "first")
                ]
                closed = [t for t in entries if t["exit_date"][:4] == year]
                group[side] = dict(
                    entry_count=len(entries),
                    closed_count=len(closed),
                    closed_pnl=math.fsum(t["pnl_amount"] for t in closed),
                )
            groups[key] = group
            components[key] = 100 * (
                group["continuous"]["closed_pnl"] / opening
                - group["fold"]["closed_pnl"] / capital
            )
    for side, annual, carried in [
        ("fold", separate, 0),
        ("continuous", continuous, carry_realized),
    ]:
        realized = math.fsum(g[side]["closed_pnl"] for g in groups.values()) + carried
        _check_amount(realized, annual["realized"])
        _check_amount(
            realized + annual["mark_change"], annual["closing"] - annual["opening"]
        )
    fold_pp = 100 * (separate["closing"] - capital) / capital
    train_pp = 100 * (continuous["closing"] - opening) / opening
    _check_amount(math.fsum(components.values()), train_pp - fold_pp)
    return dict(
        session_60=cutoff,
        session_count=len(days),
        components_pp=components,
        groups=groups,
        opening=opening,
        fold_opening=capital,
        carry_count=len(carry),
        carry_net=carry_net,
        opening_mark=prior_mark,
        closing_mark=closing_mark,
        fold_return_pp=fold_pp,
        continuous_return_pp=train_pp,
    )


def compare_year(control, candidate):
    parts = {
        k: v - control["components_pp"][k]
        for k, v in candidate["components_pp"].items()
    }
    fold = candidate["fold_return_pp"] - control["fold_return_pp"]
    continuous = candidate["continuous_return_pp"] - control["continuous_return_pp"]
    total = continuous - fold
    _check_amount(math.fsum(parts.values()), total)
    gap = math.fsum(v for k, v in parts.items() if k != "carry")
    if not gap < 0:
        raise RuntimeError("R689 new-entry gap must be negative")
    first = parts["first_unique"]
    share = first / gap
    return dict(
        session_60=control["session_60"],
        fold_delta_pp=fold,
        continuous_delta_pp=continuous,
        components_pp=parts,
        total_gap_pp=total,
        new_entry_gap_pp=gap,
        first_unique_share=share,
        remaining_new_entry_pp=gap - first,
        meets_hypothesis=first < 0 and share >= 0.5,
    )


def attribute(runs):
    if set(runs) != set(SOURCES) or any(
        set(paths) != set(WINDOWS) for paths in runs.values()
    ):
        raise RuntimeError("R689 requires exactly six paths")
    output = {}
    for year, window in FOLDS.items():
        if _sessions(runs["R673A"]["train"], year) != _sessions(
            runs["R683"]["train"], year
        ):
            raise RuntimeError("R689 candidate and control calendars differ")
        paths = {
            rid: path_components(runs[rid]["train"], runs[rid][window], year)
            for rid in SOURCES
        }
        output[year] = {**compare_year(paths["R673A"], paths["R683"]), "paths": paths}
    return output


def _r688(root):
    digest, raw = prior._read_verified_sidecar(
        root / prior.DIRECTORY / "r688_trade_attribution_result.json"
    )
    if digest != "d477d8226dbf7b6c6e6be6426e1dbffaf3685734fe26ff2e783b71b74c22f38a":
        raise RuntimeError("R689 frozen R688 result changed")
    return digest, json.loads(raw)


def preregistration_payload(root=ROOT):
    # Reuse R688's full chain of original manifests, runtime and helper hashes.
    pre_sha, pre = prior._verify_binding(root)
    digest, result = _r688(root)
    records = {
        key: result["metrics"]["source_runs"][key]
        for rid in SOURCES
        for w in WINDOWS
        for key in (f"{rid}|{w}|2x",)
    }
    if (
        result["preregistration_sha256"] != pre_sha
        or result["metrics"]["source_runs"] != pre["parameters"]["source_runs"]
        or len({v["run_id"] for v in records.values()}) != 6
    ):
        raise RuntimeError("R689 source binding mismatch")
    hashes = {
        "plan": prior.sha256_file(root / PLAN),
        "test": prior.sha256_file(
            root / "backend/tests/test_research_r689_first_cycle_attribution.py"
        ),
        "r688_result": digest,
        "r688_preregistration": pre_sha,
        "r688_runner": pre["runner_sha256"],
        "current_members": pre["input_hashes"]["current_members"],
        **{key: v["manifest_sha256"] for key, v in records.items()},
    }
    return _declaration(
        hashes, records, [digest, *(prior.SOURCES[rid][2] for rid in SOURCES)]
    )


def _declaration(hashes, records, source_hashes):
    base = prior._declaration(hashes, records, source_hashes)
    params = base["parameters"]
    return prior.ResearchPreregistration.model_validate(
        {
            **base,
            "research_id": RESEARCH_ID,
            "research_type": RESEARCH_TYPE,
            "runner": RUNNER,
            "runner_sha256": prior.sha256_file(Path(__file__)),
            "data_source": "frozen_local_R688_R673A_R683",
            "question": "R683 相对等权的连续训练新建仓缺口是否主要来自首 60 个交易日的独有建仓？",
            "hypothesis": "2023、2024 各年均有 U < 0 且 U/D >= 0.5。",
            "sample": {
                **base["sample"],
                "train_end": "2024-12-31",
                "years": list(FOLDS),
            },
            "parameters": {
                "plan": PLAN,
                "source_runs": records,
                "source_result_hashes": source_hashes,
                "windows": list(WINDOWS),
                "first_sessions": FIRST,
                "trade_key": params["trade_key"],
                "standard_validation": params["standard_validation"],
                "selection": False,
                "blind": False,
                "accounting": "Within strategy, continuous minus separate fold using own opening equity. Then R683 minus R673A in pp. Closed net PnL by entry cohort, closing open PnL separate. CNY tolerance 1e-6.",
                "D": "Total annual gap less carry contribution (carry realized net less opening open PnL). Require D < 0.",
                "U": "First 60 equity dates, continuous-only minus fold-only closed contribution. U/D signed and uncapped.",
                "run_ids": params["run_ids"],
            },
            "gates": {
                **base["gates"],
                "replay_count": 6,
                "minimum_share_each_year": 0.5,
            },
            "falsification_checks": [
                "Either year U >= 0 or U/D < 0.5 refutes the joint hypothesis.",
                "Stop on source, signature, curve, stats, count, amount or calendar mismatch, ambiguous keys, nonnegative D, unresolved carry or open first-cycle entry.",
            ],
        }
    ).model_dump(mode="json")


def freeze_preregistration(root=ROOT):
    path = root / RESEARCH_PREREGISTRATION
    payload = preregistration_payload(root)
    with prior.FileLock(root / "data/factor_research/.write.lock"):
        if path.exists() or path.with_name(path.name + ".sha256").exists():
            raise FileExistsError(path)
        prior.atomic_write_json(path, payload)
        prior.atomic_write_sidecar(path)
    return path


def _verify_binding(root):
    digest, raw = prior._read_verified_sidecar(root / RESEARCH_PREREGISTRATION)
    frozen = json.loads(raw)
    current = preregistration_payload(root)
    current["created_at"] = frozen["created_at"]
    if prior.json_digest(current) != prior.json_digest(frozen):
        raise RuntimeError("R689 preregistration drift")
    return digest, frozen


def _worker(rid, execute):
    _, frozen = _verify_binding(ROOT)
    _, pre, rows, _ = prior._source(ROOT, rid)
    if rid == "R673A":
        adapter = prior.recovery.base
        loaded = adapter._load_prepared(ROOT)
    elif rid == "R683":
        import research_r683_accrual_residual as candidate

        adapter = candidate.V4_BASE.runner
        loaded = candidate._load_candidate_prepared(ROOT)
    else:
        raise ValueError("R689 unknown source")
    prior._check_prepared(loaded, pre, rid, frozen["input_hashes"]["current_members"])
    service = loaded["service"]
    output = {}
    for w in WINDOWS:
        row = rows[w]
        manifest = prior._manifest(ROOT, row)
        config = adapter._config_for(loaded, row["variant"], w, "2x")
        prepared = loaded["prepared_by_window"][w]
        effective = service._config_to_dict(config)
        effective["params"] = service._normalize_params(
            config.params, service.strategy_engine.get(config.strategy_id)
        )
        if (
            effective != manifest["config"]
            or prior.json_digest(effective) != manifest["config_sha256"]
            or prepared.signature != service._matrix_prepare_signature(config)
        ):
            raise RuntimeError(f"R689 config or signature drift {rid}/{w}")
        if rid == "R683":
            bound = pre["parameters"]["candidate_prepared_matrix_binding"][
                f"{row['variant']}|{w}|2x"
            ]
            if not (
                prior.json_digest(prepared.signature)
                == prior.json_digest(bound["prepared_signature"])
                == prior.json_digest(bound["config_signature"])
                and loaded["score_binding"][w]
                == bound["score_binding"]
                == row["score_binding"]
            ):
                raise RuntimeError("R689 candidate binding drift")
        if not execute:
            continue
        result = service.run(
            config,
            prepared=prepared,
            result_policy=prior.BacktestResultPolicy(include_monte_carlo=False),
        )
        trades = prior._checked_trades(result, row, loaded["p5"]._select_stats)
        if not all(
            prior.recovery.replay_checks(
                manifest, result, row["stats"], trades
            ).values()
        ):
            raise RuntimeError(f"R689 manifest summary mismatch {rid}/{w}")
        prior.r669._validate_duration_calendar(
            trades, prepared=prepared, label=f"{rid}/{w}"
        )
        prior._profile(trades)
        curve = result.equity_curve
        output[w] = dict(
            trades=trades,
            dates=[p["date"][:10] for p in curve],
            annual=prior.annual_bridge(
                trades,
                curve,
                config.initial_capital,
                row["metrics"]["comparison"]["yearly"],
            ),
        )
    return output


def _isolated(rid, execute):
    with ProcessPoolExecutor(
        1, mp_context=multiprocessing.get_context("spawn")
    ) as executor:
        return executor.submit(_worker, rid, execute).result()


LIMITS = [
    "仅复核固定 283 只历史样本，存在幸存者与事后选择偏差。R683 训练入选、验证未确认，原结论不变。",
    "按实际建仓日归组，首 60 个交易日内建仓的当年整笔净额可以包含第 60 日以后的盈亏。",
    "年末浮盈单列。共同建仓的规模和退出可不同，独有交易的会计贡献不识别年初仓位的因果效应。",
]


def _result(digest, pre, years):
    params = pre["parameters"]
    return prior.ResearchResultEnvelope.model_validate(
        {
            **{
                k: pre[k]
                for k in (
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
            "gate_results": {
                **pre["gates"],
                "all_replays_exact": True,
                "trade_reconciliations_passed": True,
                "hypothesis_supported": all(
                    years[y]["meets_hypothesis"] for y in FOLDS
                ),
            },
            "metrics": {
                "standard_validation": params["standard_validation"],
                "source_runs": params["source_runs"],
                "years": years,
            },
            "source_result_hashes": params["source_result_hashes"],
            "formal_evidence": None,
            "known_limits": LIMITS,
            "negative_knowledge": [
                f"{y} does not support first-cycle concentration."
                for y in FOLDS
                if not years[y]["meets_hypothesis"]
            ],
        }
    )


def render_markdown(years):
    verdict = "支持" if all(years[y]["meets_hypothesis"] for y in FOLDS) else "否定"
    lines = [
        "# R689 首 60 个交易日建仓归因",
        "",
        f"{verdict}两年首段独有建仓均解释至少一半缺口的假设。按各自年初权益归一，先算连续减分折，再算 R683 减 R673A，原 2x 成本。除占比外单位为百分点。",
        "",
        "|年|第 60 个交易日|首段独有 U|首段共同|后段独有已平仓|后段共同已平仓|年末浮盈|新建仓缺口 D|其余项 D−U|U/D|带入|总差额|",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for year, row in years.items():
        p = row["components_pp"]
        lines.append(
            f"|{year}|{row['session_60']}|{p['first_unique']:+.6f}|{p['first_common']:+.6f}|{p['later_unique']:+.6f}|{p['later_common']:+.6f}|{p['closing_mark']:+.6f}|{row['new_entry_gap_pp']:+.6f}|{row['remaining_new_entry_pp']:+.6f}|{row['first_unique_share']:.2%}|{p['carry']:+.6f}|{row['total_gap_pp']:+.6f}|"
        )
    return "\n".join(
        [
            *lines,
            "",
            "D−U 为正时，其余项抵消首段损失。带入贡献已扣年初浮盈，总差额等于 D 加带入贡献。",
            "",
            *LIMITS,
            "",
        ]
    )


def run_study(root=ROOT):
    if (root / prior.DIRECTORY / "r689_first_cycle_attribution_result.json").exists():
        raise FileExistsError("R689 already published")
    digest, pre = _verify_binding(root)
    runs = {rid: _isolated(rid, True) for rid in SOURCES}
    years = attribute(runs)
    baseline = _r688(root)[1]["metrics"]["year_boundaries"]
    for rid, windows in runs.items():
        train = windows["train"]
        for year, w in FOLDS.items():
            expected = baseline[f"{rid}/{year}"]
            if (
                train["annual"][year] != expected["continuous"]
                or prior.entry_comparison(windows[w]["trades"], train["trades"], year)
                != expected["entries"]
            ):
                raise RuntimeError("R689 R688 year boundary mismatch")
            _check_amount(
                years[year]["paths"][rid]["fold_return_pp"],
                100 * expected["fold_return"],
            )
    if _verify_binding(root)[0] != digest:
        raise RuntimeError("R689 preregistration changed during replay")
    result = _result(digest, pre, years)
    published = prior.publish_research_artifacts(
        root / "data",
        preregistration_path=root / RESEARCH_PREREGISTRATION,
        result=result,
        markdown=render_markdown(years),
        operation="r689_first_cycle_attribution_published",
    )
    return {
        "ledger_record_id": published.ledger_record_id,
        "result_sha256": published.result_sha256,
        "markdown_sha256": published.markdown_sha256,
        "hypothesis_supported": result.gate_results["hypothesis_supported"],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group(required=True)
    for option in ("design-check", "freeze-preregistration", "preflight", "run"):
        actions.add_argument("--" + option, action="store_true")
    args = parser.parse_args(argv)
    if args.freeze_preregistration:
        out = {"preregistration": str(freeze_preregistration().relative_to(ROOT))}
    elif args.run:
        out = run_study()
    else:
        if args.preflight:
            _verify_binding(ROOT)
            for rid in SOURCES:
                _isolated(rid, False)
        else:
            preregistration_payload(ROOT)
        out = {
            "research_id": RESEARCH_ID,
            "status": "passed",
            "source_records": 6,
            "prepared": args.preflight,
            "replays_executed": 0,
        }
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
