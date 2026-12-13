#!/usr/bin/env python3
"""R688: reconcile fifteen frozen 2x paths before comparing closed trades."""

from __future__ import annotations

import argparse
import importlib
import json
import math
import multiprocessing
import re
import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT / "scripts", ROOT / "backend"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import research_r658_high_return_attribution as r658  # noqa: E402
import research_r669_k7_trade_lifecycle_attribution as r669  # noqa: E402
import research_r673a_runtime_score_weight_recovery as recovery  # noqa: E402

from app.backtest.evidence import json_digest  # noqa: E402
from app.backtest.strategy import BacktestResultPolicy  # noqa: E402
from app.factor_research.locking import (  # noqa: E402
    FileLock,
    atomic_write_json,
    atomic_write_sidecar,
)
from app.factor_research.research_contract import (  # noqa: E402
    ResearchPreregistration,
    ResearchResultEnvelope,
    _read_verified_sidecar,
    publish_research_artifacts,
)

RESEARCH_ID = "R688"
RESEARCH_TYPE = "attribution"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r688_trade_attribution_preregistration.json"
)
RUNNER = "scripts/research_r688_trade_attribution.py"
DIRECTORY = Path(RESEARCH_PREREGISTRATION).parent
SOURCES = {
    "R673A": (
        "r673a_runtime_score_weight_recovery",
        recovery.base.CONTROL_VARIANT,
        "0b33acdb49ea097ba0a5b8538eaf0841d2dd718721a31bb60bd5179d7b9d8a88",
    ),
    "R683": (
        "r683_accrual",
        "accrual_low_rank_core_residual_w0p05",
        "40f84164dc0d4b708d4b830688cb65cac98122c79111ad794e017a07bff3c133",
    ),
    "R684": (
        "r684_ocf_ni",
        "ocf_ni_high_rank_core_residual_w0p05",
        "6911a65f1a690efc128cf88bd44578da5c2b755d10f2887767d4fd4e984c2398",
    ),
}
WINDOWS = ("train", "f1", "f2", "f3", "full")
EXIT_REASONS = ("end", "stop_loss", "max_hold", "signal")
sha256_file = r669.sha256_file


def _source(root: Path, rid: str):
    prefix, variant, digest = SOURCES[rid]
    pre_sha, pre_raw = _read_verified_sidecar(root / DIRECTORY / f"{prefix}_preregistration.json")
    result_sha, raw = _read_verified_sidecar(root / DIRECTORY / f"{prefix}_result.json")
    pre, result = json.loads(pre_raw), json.loads(raw)
    params = pre["parameters"]
    if not (
        result_sha == digest
        and result["preregistration_sha256"] == pre_sha
        and result["research_id"] == pre["research_id"] == rid
        and result["runner"] == pre["runner"]
        and result["runner_sha256"] == pre["runner_sha256"] == sha256_file(root / pre["runner"])
        and result["output_policy"] == r669.output_policy()
        and params["fixed_universe"]["selected_symbols_sha256"]
        == recovery.base.FIXED_SYMBOLS_SHA256
        and pre["sample"]["pit_end"] == "2026-11-05"
        and params["runtime_code_binding"] == result["metrics"]["runtime_binding"]
    ):
        raise RuntimeError(f"R688 frozen source mismatch: {rid}")
    runs = result["metrics"]["runs"]

    def select(name):
        selected = [
            row
            for row in runs
            if row["variant"] == name and row["cost"] == "2x" and row["window"] in WINDOWS
        ]
        rows = {row["window"]: row for row in selected}
        if set(rows) != set(WINDOWS) or len(selected) != len(rows):
            raise RuntimeError(f"R688 source run grid changed: {name}")
        return rows

    return pre_sha, pre, select(variant), select(recovery.base.CONTROL_VARIANT)


def _manifest(root: Path, row: dict):
    run_id = row["run_id"]
    relative = f"backtest_runs/{run_id}.json"
    path = root / "data" / relative
    if not (
        re.fullmatch("[0-9a-f]{10,32}", run_id)
        and row["manifest_path"] == relative
        and not path.is_symlink()
        and sha256_file(path) == row["manifest_sha256"]
    ):
        raise RuntimeError("R688 manifest identity mismatch")
    manifest = json.loads(path.read_bytes())
    statuses = {"persistence": "saved", "lookahead": "passed", "execution_timing": "passed"}
    evidence = row["formal_evidence"]
    if not (
        manifest["run_id"] == run_id
        and manifest["config_sha256"] == json_digest(manifest["config"])
        and all(evidence[k] == row[k] for k in ("run_id", "manifest_path", "manifest_sha256"))
        and all(manifest[k]["status"] == evidence[k] == v for k, v in statuses.items())
    ):
        raise RuntimeError(f"R688 manifest evidence mismatch: {run_id}")
    return manifest


def preregistration_payload(root: Path = ROOT):
    hashes = {
        "spec": sha256_file(root / "docs/superpowers/specs/2026-12-14-r688-trade-attribution.md"),
        "plan": sha256_file(root / "docs/superpowers/plans/2026-12-14-r688-trade-attribution.md"),
        "test": sha256_file(root / "backend/tests/test_research_r688_trade_attribution.py"),
        "current_members": sha256_file(root / "data/hs300/current_members.json"),
    }
    hashes["r687_context"], _ = _read_verified_sidecar(
        root / DIRECTORY / "r687_fold_path_attribution_result.json"
    )
    amendment = root / DIRECTORY / "r683_result_label_amendment_2026-12-13.json"
    hashes["r683_amendment"], raw = _read_verified_sidecar(amendment)
    if (
        hashes["r683_amendment"]
        != "3778031a1bcff9b176092749f227659c5504c004bcb1617ba282f3a0a9192663"
        or json.loads(raw)["rows"][0]["result_sha256"] != SOURCES["R683"][2]
    ):
        raise RuntimeError("R688 R683 amendment mismatch")
    helpers = {
        "scripts/research_factor_increment_p5.py",
        "scripts/research_factor_set_portfolio.py",
        "backend/app/factor_research/research_contract.py",
        "backend/app/factor_research/locking.py",
    }
    for prefix in (
        "530_",
        "531_",
        "537_",
        "539_",
        "542_",
        "545_",
        "554_",
        "578_",
        "630_",
        "634a_",
        "636_",
        "644_",
        "645_",
        "651_",
        "652a_",
        "654_",
        "658_",
        "669_",
        "676_",
        "677_",
        "677a_",
    ):
        helpers.update(
            p.relative_to(root).as_posix()
            for p in (root / "scripts").glob(f"research_r{prefix}*.py")
        )
    records = {}
    runtime = recovery.base.current_runtime_binding()
    for rid, (_, variant, digest) in SOURCES.items():
        pre_sha, pre, rows, controls = _source(root, rid)
        hashes[f"{rid}_result"] = digest
        hashes[f"{rid}_preregistration"] = pre_sha
        hashes[f"{rid}_current_members"] = pre["input_hashes"]["current_members"]
        params = pre["parameters"]
        helpers.add(pre["runner"])
        if params["runtime_code_binding"] != runtime:
            raise RuntimeError(f"R688 v0.4.4 runtime drift: {rid}")
        for path, helper in params["bound_research_helpers"].items():
            if sha256_file(root / path) != helper["sha256"]:
                raise RuntimeError(f"R688 helper drift: {path}")
            helpers.add(path)
        if rid == "R673A":
            reference = controls
        for w in WINDOWS:
            row = rows[w]
            if any(
                controls[w][k] != reference[w][k]
                for k in ("run_id", "manifest_sha256", "stats", "trade_count", "metrics")
            ):
                raise RuntimeError(f"R688 control provenance mismatch: {rid}/{w}")
            manifest = _manifest(root, row)
            key = f"{rid}|{w}|2x"
            hashes[key] = row["manifest_sha256"]
            records[key] = {
                "variant": variant,
                "run_id": row["run_id"],
                "manifest_path": row["manifest_path"],
                "manifest_sha256": row["manifest_sha256"],
                "config_sha256": manifest["config_sha256"],
                "curve_sha256": row["metrics"]["comparison"]["curve_sha256"],
                "stats_sha256": json_digest(row["stats"]),
                "trade_count": row["trade_count"],
            }
    if len({r["run_id"] for r in records.values()}) != 15:
        raise RuntimeError("R688 requires 15 distinct source manifests")
    hashes.update({path: sha256_file(root / path) for path in sorted(helpers)})
    return _declaration(hashes, records, [s[2] for s in SOURCES.values()])


def _declaration(hashes, records, source_hashes):
    validation = {
        "schema_version": 1,
        "suite_version": "v1",
        **{
            suite: {
                "required": False,
                "status": "not_applicable",
                "reason": "Frozen-path trade attribution without new paths or parameter search.",
            }
            for suite in ("gbm", "parameter_mc")
        },
    }
    return ResearchPreregistration.model_validate(
        {
            "research_id": RESEARCH_ID,
            "research_type": RESEARCH_TYPE,
            "study_scope": "research_only",
            "question": "R683、R684 相对 R673 等权的交易净盈亏差如何分解，跨年与期末结算涉及多少交易？",
            "hypothesis": "共同交易的净盈亏差可能非零，新增减移除未必解释全部净盈亏差。",
            "runner": RUNNER,
            "runner_sha256": sha256_file(Path(__file__)),
            "data_source": "frozen_local_R673A_R683_R684",
            "input_hashes": hashes,
            "parameters": {
                "windows": list(WINDOWS),
                "source_runs": records,
                "source_result_hashes": source_hashes,
                "standard_validation": validation,
                "trade_key": ["symbol", "entry_date"],
                "exit_reasons": list(EXIT_REASONS),
                "cross_year": "entry year < exit year, whole-trade net PnL",
                "accounting": "common candidate minus control + added - removed, CNY, tolerance 1e-6",
                "member_cache": "Bind current file separately. Require exact fixed universe, coverage, matrix and score hashes.",
                "annual_accounting": "Yearly realized PnL plus change in unrealized PnL divided by opening equity. Match fold and train by entry year, compare exit date and reason.",
                "run_ids": "Only new persisted formal IDs counted. Transient replay IDs discarded.",
                "selection": False,
                "blind": False,
            },
            "sample": {
                "symbols": 283,
                "hs300": False,
                "cutoff": "2026-11-05",
                "survivorship_bias": True,
                "historical_pit_claim": False,
            },
            "execution": {
                "matching": "open_t+1",
                "cost_multiplier": 2,
                "leverage": "none",
                "max_exposure_pct": 1,
            },
            "gates": {
                "replay_count": 15,
                "new_backtests": 0,
                "new_run_ids": 0,
                "reselect_performed": False,
                "factor_promoted": False,
            },
            "falsification_checks": [
                "Any manifest/config, curve digest, selected stats or trade-count mismatch stops publication.",
                "Ambiguous trade keys or inconsistent PnL stop attribution.",
            ],
            "output_policy": r669.output_policy(),
            "created_at": datetime.now().astimezone(),
        }
    ).model_dump(mode="json")


def freeze_preregistration(root: Path = ROOT):
    payload = preregistration_payload(root)
    path = root / RESEARCH_PREREGISTRATION
    with FileLock(root / "data/factor_research/.write.lock"):
        if path.exists() or path.with_name(path.name + ".sha256").exists():
            raise FileExistsError(path)
        atomic_write_json(path, payload)
        atomic_write_sidecar(path)
    return path


def _verify_binding(root: Path):
    digest, raw = _read_verified_sidecar(root / RESEARCH_PREREGISTRATION)
    frozen = json.loads(raw)
    current = preregistration_payload(root)
    current["created_at"] = frozen["created_at"]
    if json_digest(current) != json_digest(frozen):
        raise RuntimeError("R688 preregistration drift")
    return digest, frozen


def _checked_trades(result, source, select_stats):
    if result.error or getattr(result, "evidence", None):
        raise RuntimeError("R688 invalid non-evidence replay")
    stats = select_stats(result.stats)
    r658.validate_replay(
        source=source,
        curve_sha256=r658._curve_sha256(result.equity_curve),
        stats=stats,
        trade_count=len(result.trades),
    )
    if stats["n_trades"] != len(result.trades) or json_digest(stats) != json_digest(
        source["stats"]
    ):
        raise RuntimeError("R688 selected stats mismatch")
    return result.trades


def _check_prepared(loaded, pre, rid, cache_hash):
    params = pre["parameters"]
    matrix = params["prepared_matrix_binding"]
    scores = matrix["score_binding"] if rid == "R673A" else params["candidate_score_binding"]
    if (
        loaded["current_runtime_binding"] != params["runtime_code_binding"]
        or loaded["prepared_matrix"] != matrix["windows"]
        or loaded["score_binding"] != scores
    ):
        raise RuntimeError(f"R688 {rid} runtime, matrix or score drift")
    # The legacy R657A loader reports its original runtime. R673 independently
    # checks the executing v0.4.4 files and simulator. Bind the cache wrapper
    # separately since its fetch timestamp differs between the three studies.
    for key, digest in loaded["input_hashes"].items():
        if key.startswith("runtime_"):
            continue
        expected = cache_hash if key == "current_members" else pre["input_hashes"][key]
        if digest != expected:
            raise RuntimeError(f"R688 {rid} input drift: {key}")
    if rid != "R673A" and loaded["score_fingerprint"] != params["candidate_score_fingerprint"]:
        raise RuntimeError(f"R688 {rid} candidate score fingerprint mismatch")


def annual_bridge(trades, curve, capital, expected):
    """Reconcile realized exits plus change in open PnL with the original yearly returns."""
    last = {str(p["date"])[:4]: p for p in curve}
    if curve[-1]["positions"] or not math.isclose(
        math.fsum(t["pnl_amount"] for t in trades),
        curve[-1]["value"] - capital,
        abs_tol=1e-6,
        rel_tol=0,
    ):
        raise RuntimeError("R688 terminal equity mismatch")
    opening = curve[0]["value"]
    if opening != capital or set(last) != {r["year"] for r in expected}:
        raise RuntimeError("R688 unexpected calendar or initial equity")
    annual = {}
    for row in expected:
        year = row["year"]
        closing = last[year]["value"]
        realized = math.fsum(t["pnl_amount"] for t in trades if t["exit_date"][:4] == year)
        change = round(closing - opening - realized, 2)
        if not math.isclose(
            (realized + change) / opening, row["strategy_return"], rel_tol=0, abs_tol=1e-8
        ):
            raise RuntimeError("R688 yearly return mismatch")
        carry = [t for t in trades if t["entry_date"][:4] < year <= t["exit_date"][:4]]
        annual[year] = dict(
            opening=opening,
            closing=closing,
            realized=realized,
            mark_change=change,
            realized_return=realized / opening,
            mark_return=change / opening,
            carry_in=_amount(r669.summarize_trades(carry)),
        )
        opening = closing
    return annual


def entry_comparison(fold, train, year):
    aligned = r669.align_trade_sets(fold, [t for t in train if t["entry_date"][:4] == year])
    if aligned["status"] != "aligned":
        raise ValueError("R688 ambiguous entry comparison")
    return dict(
        common=len(aligned["common"]),
        fold_only=len(aligned["removed"]),
        continuous_only=len(aligned["added"]),
        changed_exit=sum(
            any(a[k] != b[k] for k in ("exit_date", "exit_reason")) for a, b in aligned["common"]
        ),
    )


def _worker(rid: str, execute: bool):
    _, frozen = _verify_binding(ROOT)
    _, pre, rows, _ = _source(ROOT, rid)
    if rid == "R673A":
        adapter = recovery.base
        loaded = adapter._load_prepared(ROOT)
    else:
        candidate = importlib.import_module(f"research_{SOURCES[rid][0]}_residual")
        adapter = candidate.V4_BASE.runner
        loaded = candidate._load_candidate_prepared(ROOT)
    _check_prepared(loaded, pre, rid, frozen["input_hashes"]["current_members"])
    service = loaded["service"]
    trades = {}
    for window in WINDOWS:
        source = rows[window]
        manifest = _manifest(ROOT, source)
        variant = source["variant"]
        config = adapter._config_for(loaded, variant, window, "2x")
        prepared = loaded["prepared_by_window"][window]
        effective = service._config_to_dict(config)
        effective["params"] = service._normalize_params(
            config.params, service.strategy_engine.get(config.strategy_id)
        )
        if (
            effective != manifest["config"]
            or json_digest(effective) != manifest["config_sha256"]
            or prepared.signature != service._matrix_prepare_signature(config)
        ):
            raise RuntimeError(f"R688 config or signature drift: {rid}/{window}")
        if rid == "R673A":
            checks = adapter._typed_config_checks(config, adapter.variant_specs()[0], window, "2x")
        else:
            checks = adapter._config_checks(config, prepared, window, "2x", service)
            bound = pre["parameters"]["candidate_prepared_matrix_binding"][f"{variant}|{window}|2x"]
            checks["frozen_signature"] = (
                json_digest(prepared.signature)
                == json_digest(bound["prepared_signature"])
                == json_digest(bound["config_signature"])
            )
            checks["scores"] = (
                loaded["score_binding"][window] == bound["score_binding"] == source["score_binding"]
            )
        if not all(checks.values()):
            raise RuntimeError(f"R688 execution binding changed: {rid}/{window}")
        if execute:
            result = service.run(
                config,
                prepared=prepared,
                result_policy=BacktestResultPolicy(include_monte_carlo=False),
            )
            verified = _checked_trades(result, source, loaded["p5"]._select_stats)
            if not all(
                recovery.replay_checks(manifest, result, source["stats"], verified).values()
            ):
                raise RuntimeError(f"R688 manifest summary mismatch: {rid}/{window}")
            r669._validate_duration_calendar(verified, prepared=prepared, label=f"{rid}/{window}")
            trades[window] = (
                verified,
                annual_bridge(
                    verified,
                    result.equity_curve,
                    config.initial_capital,
                    source["metrics"]["comparison"]["yearly"],
                ),
            )
    return trades


def _isolated(rid, execute):
    # R683 and R684 activate different module globals on the private R675 runner.
    with ProcessPoolExecutor(1, mp_context=multiprocessing.get_context("spawn")) as executor:
        return executor.submit(_worker, rid, execute).result()


def _amount(summary):
    return {k: summary[k] for k in ("trade_count", "net_pnl")}


def _profile(trades):
    cross = []
    by_exit = {reason: [] for reason in EXIT_REASONS}
    for trade in trades:
        start, end = date.fromisoformat(trade["entry_date"]), date.fromisoformat(trade["exit_date"])
        if start >= end or trade["exit_reason"] not in by_exit:
            raise ValueError("R688 invalid exit reason or holding period")
        if not math.isclose(
            trade["exit_value"] - trade["entry_value"], trade["pnl_amount"], rel_tol=0, abs_tol=1e-6
        ):
            raise ValueError("R688 trade value mismatch")
        if start.year < end.year:
            cross.append(trade)
        by_exit[trade["exit_reason"]].append(trade)
    return {
        **_amount(r669.summarize_trades(trades)),
        "cross_year": _amount(r669.summarize_trades(cross)),
        "exits": {
            reason: _amount(r669.summarize_trades(group)) for reason, group in by_exit.items()
        },
    }


def attribute_pair(control, candidate):
    # R669 labels its two positional arguments p10 and p15. Both sides here are p10/c3.
    match = r669.added_trade_attribution(control, candidate)
    common = match["common"]
    delta = common["net_pnl_delta"] + match["added"]["net_pnl"] - match["removed"]["net_pnl"]
    if not math.isclose(delta, match["net_pnl_delta"], rel_tol=0, abs_tol=1e-6):
        raise RuntimeError("R688 PnL attribution mismatch")
    return {
        "control": _profile(control),
        "candidate": _profile(candidate),
        "common": {
            "trade_count": match["counts"]["common"],
            "control_net_pnl": common["p10"]["net_pnl"],
            "candidate_net_pnl": common["p15"]["net_pnl"],
            "net_pnl_delta": common["net_pnl_delta"],
        },
        "added": _amount(match["added"]),
        "removed": _amount(match["removed"]),
        "net_pnl_delta": match["net_pnl_delta"],
    }


LIMITS = [
    "仅为历史交易会计归因。共同交易可有不同仓位和退出时间，金额差不能说明因果或可执行替换效果。",
    "固定 283 只，存在幸存者偏差。历史诊断不提供独立样本外证据，不改变原选择或确认结论。",
    "跨年按建仓年早于退出年统计整笔净盈亏，与退出原因重叠。期末仅指 end，递延退出按引擎保留的原因计入。",
    "窗口独立起算，不能相加。交易金额已含成本，不等于组合收益率。",
]


def render_markdown(rows, boundaries):
    def item(group):
        return f"{group['trade_count']} / {group['net_pnl']:.2f}"

    lines = [
        "# R688 固定历史交易归因",
        "",
        "R683 低应计和 R684 高经营现金流净利比均使用冻结的 0.05 残差系数，对照为 R673A 复原的 R673 等权。2x，金额单位为元。",
        "",
        "|候选与窗口|共同笔数|共同差额|新增笔数 / 净额|移除笔数 / 净额|共同差额 + 新增 − 移除|",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for key, row in rows.items():
        lines.append(
            f"|{key}|{row['common']['trade_count']}|{row['common']['net_pnl_delta']:.2f}|{item(row['added'])}|{item(row['removed'])}|{row['net_pnl_delta']:.2f}|"
        )
    lines.extend(
        [
            "",
            "各项按笔数 / 净额列示。",
            "",
            "|候选与窗口|组别|全部|跨年|期末|止损|到期|信号|",
            "|---|---|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for key, row in rows.items():
        for side in ("control", "candidate"):
            profile = row[side]
            groups = [profile, profile["cross_year"], *profile["exits"].values()]
            lines.append("|".join(["", key, side, *map(item, groups), ""]))
    lines.extend(
        [
            "",
            "## 独立分折与连续训练的年界差异",
            "",
            "每个策略按自身年初权益归一化。连续路径的已实现净盈亏与未平仓浮盈变动相加，再与独立折的收益比较。跨年交易列只记年初带入笔数。",
            "",
            "|策略与年度|跨年|共同建仓|仅分折|仅连续|共同中退出改变|分折收益|连续已实现|连续浮盈变化|连续收益|",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for key, row in boundaries.items():
        a = row["continuous"]
        e = row["entries"]
        lines.append(
            f"|{key}|{a['carry_in']['trade_count']}|{e['common']}|{e['fold_only']}|{e['continuous_only']}|{e['changed_exit']}|{row['fold_return']:.4%}|{a['realized_return']:.4%}|{a['mark_return']:.4%}|{a['realized_return'] + a['mark_return']:.4%}|"
        )
    return "\n".join([*lines, "", *LIMITS, ""])


def run_study(root: Path = ROOT):
    if (root / DIRECTORY / "r688_trade_attribution_result.json").exists():
        raise FileExistsError("R688 already published")
    digest, pre = _verify_binding(root)
    runs = {rid: _isolated(rid, True) for rid in SOURCES}
    if any(set(windows) != set(WINDOWS) for windows in runs.values()):
        raise RuntimeError("R688 incomplete replay matrix")
    boundaries = {}
    for rid, windows in runs.items():
        continuous, annual = windows["train"]
        for fold, year in zip(("f1", "f2", "f3"), ("2022", "2023", "2024"), strict=True):
            separate, yearly = windows[fold]
            boundaries[f"{rid}/{year}"] = dict(
                continuous=annual[year],
                fold_return=yearly[year]["realized_return"] + yearly[year]["mark_return"],
                entries=entry_comparison(separate, continuous, year),
            )
    rows = {
        f"{rid}/{w}": attribute_pair(runs["R673A"][w][0], runs[rid][w][0])
        for rid in ("R683", "R684")
        for w in WINDOWS
    }
    if _verify_binding(root)[0] != digest:
        raise RuntimeError("R688 preregistration changed during replay")
    params = pre["parameters"]
    result = ResearchResultEnvelope.model_validate(
        {
            **{
                key: pre[key]
                for key in (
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
            },
            "metrics": {
                "standard_validation": params["standard_validation"],
                "source_runs": params["source_runs"],
                "attribution": rows,
                "year_boundaries": boundaries,
            },
            "source_result_hashes": params["source_result_hashes"],
            "formal_evidence": None,
            "known_limits": LIMITS,
            "negative_knowledge": [
                "R683 follows its label amendment. R688 does not change candidate selection or validation."
            ],
        }
    )
    published = publish_research_artifacts(
        root / "data",
        preregistration_path=root / RESEARCH_PREREGISTRATION,
        result=result,
        markdown=render_markdown(rows, boundaries),
        operation="r688_trade_attribution_published",
    )
    return {
        "published": {
            "ledger_record_id": published.ledger_record_id,
            "result_sha256": published.result_sha256,
            "markdown_sha256": published.markdown_sha256,
        }
    }


def main(argv: list[str] | None = None):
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
            "prepared": args.preflight,
            "source_records": 15,
            "replays_executed": 0,
        }
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
