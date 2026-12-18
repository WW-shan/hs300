#!/usr/bin/env python3
"""Freeze-only preregistration builder for terminal and macro impact studies.

This runner validates bindings and schemas only. The actual comparison entry
point is intentionally unavailable until the preregistrations are reviewed and
the frozen state has been pushed and verified.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for _directory in (ROOT / "scripts", ROOT / "backend"):
    if str(_directory) not in sys.path:
        sys.path.insert(0, str(_directory))

import research_r714_financial_correction_replay as r714  # noqa: E402

RESEARCH_TYPE = "diagnostic_simulation"
T_ID = "T-R714"
M_ID = "M-R775"
T_PREFIX = "r804_t_r714_terminal_impact"
M_PREFIX = "r804_m_r775_macro_impact"
T_PREREG = ROOT / f"data/factor_research/research/{T_PREFIX}_preregistration.json"
M_PREREG = ROOT / f"data/factor_research/research/{M_PREFIX}_preregistration.json"
PLAN = ROOT / "docs/research-audits/2026-12-19-terminal-macro-impact-design.md"
OLD_SIMULATOR_REV = "96151ea1980351fcdf72538e7938c462050a0f3c"
OLD_SIMULATOR_PATH = "packages/tivelo-backtest/src/tivelo_backtest/legacy/simulator.py"
OLD_SIMULATOR_SHA256 = "b39ef1017bcd02e8d2c55568f97e936392fa9b124ca8377b8c1eb5ea3e82ec94"
REQUIRED_RUNTIME_FILES = (
    "backtest/engine.py",
    "backtest/strategy.py",
    "backtest/matrix.py",
    "strategy/engine.py",
    "strategy/scoring.py",
)
LIMITS = [
    "固定 R630 当前283池与2026-11-05截止；该历史样本有幸存者偏差，不构成独立前向样本外证据。",
    "T轴只比较旧/修复撮合，固定R714/R775评分、成员池、窗口和配置；M轴只比较原全训练阈值与R707严格过去252个有限观测阈值，固定修复撮合及其他输入。",
    "R577A宏观配对曾使用validation；严格过去阈值不能恢复独立OOS。",
    "冻结前只执行输入、schema、评分/矩阵/配置摘要绑定与合成检查；本runner不计算IC/收益、不调用撮合或发布。",
    "结果不要求收益改善或验证转正；不激活版本、不建账户、不生成目标/订单、不采集前向数据、不创建任务。",
]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _canonical_sha256(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    return hashlib.sha256(raw).hexdigest()


def _source_prereg(root: Path, prefix: str) -> tuple[Path, dict[str, Any], str]:
    path = root / f"data/factor_research/research/{prefix}_preregistration.json"
    digest = r714.r710.runtime.verify_sidecar(path)
    payload = json.loads(path.read_bytes())
    r714.r710.prior.ResearchPreregistration.model_validate(payload)
    return path, payload, digest


def _runtime_code_binding(root: Path) -> dict[str, Any]:
    runtime = r714.r710.runtime.runtime_version()
    code_files = runtime.get("code_files") or {}
    files = {path: code_files.get(path) for path in REQUIRED_RUNTIME_FILES}
    missing = [path for path, digest in files.items() if not isinstance(digest, str) or len(digest) != 64]
    if missing:
        raise ValueError(f"runtime code binding is incomplete: {missing}")
    from tivelo_backtest.legacy import simulator

    implementation = Path(simulator.__file__).resolve()
    return {
        "code_sha256": runtime["code_sha256"],
        "files": {**code_files, OLD_SIMULATOR_PATH: OLD_SIMULATOR_SHA256,
                   str(implementation.relative_to(root)).replace("\\", "/"): _sha256(implementation)},
        "required_files": list(REQUIRED_RUNTIME_FILES),
        "application": runtime.get("application"),
        "python": runtime.get("python"),
        "polars": runtime.get("polars"),
        "numpy": runtime.get("numpy"),
        "score_weight_implementation": {
            "path": r714.r710.runtime.SCORE_WEIGHT_IMPLEMENTATION,
            "sha256": r714.r710.runtime.sha256(implementation),
        },
        "measured_before_any_return_run": True,
    }


def _geometry_and_score_bindings(
    r714_payload: dict[str, Any], r775_payload: dict[str, Any]
) -> tuple[dict[str, Any], dict[str, Any]]:
    p714 = r714_payload["parameters"]["prepared_matrix_binding"]
    p775 = r775_payload["parameters"]["prepared_matrix_binding"]
    windows714, windows775 = p714["windows"], p775["windows"]
    if set(windows714) != set(windows775):
        raise ValueError("R714/R775 prepared matrix windows differ")
    geometry: dict[str, Any] = {}
    for name in sorted(windows714):
        a, b = windows714[name], windows775[name]
        fields = ("symbols", "dates", "rows", "close_sha256")
        if any(a.get(field) != b.get(field) for field in fields):
            raise ValueError(f"R714/R775 prepared matrix geometry differs for {name}")
        geometry[name] = {key: a[key] for key in a if key != "score_binding"}
        for field in ("symbols", "dates", "rows", "close_sha256"):
            if field not in geometry[name]:
                raise ValueError(f"prepared matrix {name} is missing {field}")
    scores = {
        "r714": p714.get("score_binding", {}),
        "r775": p775.get("score_binding", {}),
        "source": "frozen R714/R775 score arrays; R802/R803 preflights bind pure scoring leaves separately",
    }
    if not scores["r714"] or not scores["r775"]:
        raise ValueError("R714/R775 frozen score_binding is missing")
    return geometry, scores


def _input_hashes(root: Path, source_rows: dict[str, tuple[Path, dict[str, Any], str]]) -> dict[str, str]:
    hashes: dict[str, str] = {}
    for label, (_, payload, prereg_digest) in source_rows.items():
        hashes[f"source_{label}_preregistration_sha256"] = prereg_digest
        result = root / f"data/factor_research/research/{payload['parameters'].get('plan', '').split('/')[-1]}"
        source_results = payload.get("parameters", {}).get("source_results", {})
        for name, digest in source_results.items():
            hashes[f"source_{label}_{name}_sha256"] = digest
        for key, digest in payload.get("input_hashes", {}).items():
            if key.startswith(("kline_daily_enriched_", "kline_tree_")):
                existing = hashes.get(key)
                if existing is not None and existing != digest:
                    raise ValueError(f"source K-line tree binding differs: {key}")
                hashes[key] = digest
        del result
    for relative in (
        "scripts/research_r804_execution_macro_impact.py",
        "scripts/preflight_r802_signal_equivalence.py",
        "scripts/preflight_r803_macro_calibration.py",
        "scripts/preflight_r803_real_inputs.py",
        "scripts/research_r707_macro_timing.py",
        "docs/research-audits/2026-12-19-terminal-macro-impact-design.md",
    ):
        hashes[f"source_file_{relative.replace('/', '_').replace('.', '_')}"] = _sha256(root / relative)
    try:
        old_blob = subprocess.check_output(
            ["git", "--no-lazy-fetch", "show", f"{OLD_SIMULATOR_REV}:{OLD_SIMULATOR_PATH}"],
            cwd=root,
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        raise ValueError("cannot read pinned legacy simulator revision") from exc
    if hashlib.sha256(old_blob).hexdigest() != OLD_SIMULATOR_SHA256:
        raise ValueError("pinned legacy simulator bytes do not match the design")
    hashes["legacy_simulator_sha256"] = OLD_SIMULATOR_SHA256
    from tivelo_backtest.legacy import simulator

    hashes["current_simulator_sha256"] = _sha256(Path(simulator.__file__).resolve())
    return hashes


def _study_rows(payload: dict[str, Any], result: dict[str, Any], *, variant: str | None = None) -> list[dict[str, Any]]:
    rows = payload.get("parameters", {}).get("run_budget", {}).get("runs", [])
    if variant is not None:
        rows = [row for row in rows if row.get("variant") == variant]
    if not rows:
        raise ValueError(f"{payload.get('research_id')} frozen run grid is missing")
    all_rows = payload["parameters"]["run_budget"]["runs"]
    config_hashes = payload["parameters"].get("execution_config_sha256", [])
    if len(config_hashes) != len(all_rows):
        raise ValueError("source execution configuration hashes do not align with run rows")
    result_rows = result.get("metrics", {}).get("runs", [])
    bound = []
    for row in rows:
        matches = [item for item in result_rows if item.get("variant") == row.get("variant") and item.get("window") == row.get("window") and item.get("cost") == row.get("cost")]
        if len(matches) != 1:
            raise ValueError(f"source result row is missing or duplicated: {row}")
        item = matches[0]
        index = all_rows.index(row)
        replay = {key: item.get(key) for key in ("run_id", "manifest_sha256", "curve_sha256", "trades_sha256", "profile")}
        replay["config_sha256"] = config_hashes[index]
        if any(value in (None, "") for value in replay.values()):
            raise ValueError(f"old replay binding is incomplete: {row}")
        bound.append({**copy.deepcopy(row), "old_replay_binding": replay})
    return bound


def preregistration_payloads(root: Path = ROOT) -> dict[str, dict[str, Any]]:
    root = root.resolve()
    r714_path, r714_payload, r714_hash = _source_prereg(root, "r714_financial_correction_replay")
    r775_path, r775_payload, r775_hash = _source_prereg(root, "r775_r769_r768_blend")
    geometry, score_bindings = _geometry_and_score_bindings(r714_payload, r775_payload)
    runtime_binding = _runtime_code_binding(root)
    source_rows = {
        "r714": (r714_path, r714_payload, r714_hash),
        "r775": (r775_path, r775_payload, r775_hash),
    }
    hashes = _input_hashes(root, source_rows)
    r714_result_path = r714_path.with_name(r714_path.name.replace("_preregistration.json", "_result.json"))
    r775_result_path = r775_path.with_name(r775_path.name.replace("_preregistration.json", "_result.json"))
    r714.r710.runtime.verify_sidecar(r714_result_path)
    r714.r710.runtime.verify_sidecar(r775_result_path)
    r714_result = json.loads(r714_result_path.read_bytes())
    r775_result = json.loads(r775_result_path.read_bytes())
    hashes.update({
        "r714_result_sha256": r714.r710.runtime.verify_sidecar(r714_result_path),
        "r775_result_sha256": r714.r710.runtime.verify_sidecar(r775_result_path),
    })
    template = r714._verified_template()
    r714_rows = _study_rows(r714_payload, r714_result, variant="static13_cq")
    r775_rows = _study_rows(r775_payload, r775_result, variant="static13_cq_r769_r768_equal_blend")
    configs = {
        "r714": r714_payload["parameters"].get("execution_config_sha256", []),
        "r775": r775_payload["parameters"].get("execution_config_sha256", []),
    }
    common_parameters = {
        "standard_validation": copy.deepcopy(template["parameters"]["standard_validation"]),
        "portfolio_binding_required": True,
        "windows": copy.deepcopy(r714_payload["parameters"]["windows"]),
        "prepared_matrix_binding": {
            "measured_before_any_return_run": True,
            "windows": geometry,
            "score_binding": score_bindings,
        },
        "runtime_code_binding": runtime_binding,
        "source_preregistrations": {"R714": r714_hash, "R775": r775_hash},
        "source_results": {
            "R714": hashes["r714_result_sha256"],
            "R775": hashes["r775_result_sha256"],
        },
        "execution_config_sha256": configs,
        "score_binding_sha256": {
            "R714": _canonical_sha256(score_bindings["r714"]),
            "R775": _canonical_sha256(score_bindings["r775"]),
        },
        "cutoff": "2026-11-05",
        "fixed_symbols": 283,
        "survivorship_bias": True,
        "historical_pit_claim": False,
    }
    output: dict[str, dict[str, Any]] = {}
    for research_id, prefix, axis, runner_rows, sources, comparison, planned_runs in (
        (T_ID, T_PREFIX, "terminal", r714_rows, ["R714"],
         {"old_simulator_revision": OLD_SIMULATOR_REV, "old_simulator_sha256": OLD_SIMULATOR_SHA256,
          "new_simulator_sha256": hashes["current_simulator_sha256"],
          "only_changed_axis": "legacy versus corrected terminal execution"},
         2 * len(r714_rows)),
        (M_ID, M_PREFIX, "macro", r775_rows, ["R775"],
         {"old_macro_threshold": "R576 full-training calibration frozen by R775",
          "new_macro_threshold": "R707 trailing 252 finite observations strictly before signal date",
          "execution": "same corrected simulator",
          "only_changed_axis": "macro threshold calibration"},
         2 * len(r775_rows)),
    ):
        plan = copy.deepcopy(template)
        parameters = {
            **copy.deepcopy(common_parameters),
            "axis": axis,
            "sources": sources,
            "comparison": comparison,
            "run_plan": runner_rows,
            "planned_execution_count": planned_runs,
            "run_status": "blocked_pending_research_review_and_verified_push",
            "configuration_rule": "reuse frozen source windows/costs/configuration verbatim; no added search",
        }
        plan.update(
            research_id=research_id,
            research_type=RESEARCH_TYPE,
            study_scope="research_only",
            runner="scripts/research_r804_execution_macro_impact.py",
            runner_sha256=_sha256(root / "scripts/research_r804_execution_macro_impact.py"),
            data_source="project_historical_snapshot",
            input_hashes=copy.deepcopy(hashes),
            question=(
                "在固定283只股票、原评分、矩阵和配置下，旧撮合器与修复撮合器的终态执行差异如何？"
                if axis == "terminal" else
                "在固定修复撮合器、成员池、配置和窗口下，原全训练阈值与严格过去宏观阈值的条件性影响如何？"
            ),
            hypothesis=(
                "修复后的终态结算可能改变期末未平仓估值、现金和成交统计；不预设收益方向。"
                if axis == "terminal" else
                "严格过去阈值可能改变宏观状态和R775候选评分；不预设收益方向，且不恢复独立OOS。"
            ),
            parameters=parameters,
            sample={"fixed_symbols": 283, "cutoff": "2026-11-05",
                    "survivorship_bias": True, "historical_pit_claim": False},
            gates={
                "known_limits": copy.deepcopy(LIMITS),
                "comparison_axis": axis,
                "planned_execution_count": planned_runs,
                "active_version": None,
                "execution_enabled": False,
            },
            falsification_checks=[
                "旧端必须精确复现冻结curve/trades摘要及profile，否则停止比较。",
                "只改变本预注册声明的单一轴；窗口、成本、评分、成员和执行配置不得漂移。",
                "终态未知项不得补零；未平仓估值、现金、真实成交、待退出意图和闭合交易分别披露。",
                "不以收益改善、验证转正或单窗盈利作为验收条件，不扩展完整2x2网格或权重搜索。",
            ],
            created_at=datetime.now(UTC).isoformat(timespec="seconds"),
        )
        output[research_id] = r714.r710.prior.ResearchPreregistration.model_validate(plan).model_dump(mode="json")
    return output


def _verify_frozen(path: Path, expected: dict[str, Any]) -> str:
    digest = r714.r710.runtime.verify_sidecar(path)
    frozen = r714.r710.prior.ResearchPreregistration.model_validate_json(path.read_bytes()).model_dump(mode="json")
    current = {**expected, "created_at": frozen["created_at"]}
    if current != frozen:
        raise ValueError(f"{path.name} binding drift")
    return digest


def design_check(root: Path = ROOT) -> dict[str, Any]:
    payloads = preregistration_payloads(root)
    return {
        "research_ids": sorted(payloads),
        "axes": {key: value["parameters"]["axis"] for key, value in payloads.items()},
        "windows": {key: sorted(value["parameters"]["prepared_matrix_binding"]["windows"])
                     for key, value in payloads.items()},
        "planned_execution_count": {key: value["parameters"]["planned_execution_count"]
                                      for key, value in payloads.items()},
        "schema_valid": True,
        "returns_or_matching_run": False,
    }


def freeze_preregistrations(root: Path = ROOT) -> tuple[Path, Path]:
    payloads = preregistration_payloads(root)
    paths = (root / T_PREREG.relative_to(ROOT), root / M_PREREG.relative_to(ROOT))
    if any(path.exists() or path.is_symlink() for path in paths):
        raise FileExistsError("R804 preregistration target already exists; refusing overwrite")
    for path, key in zip(paths, (T_ID, M_ID), strict=True):
        raw = (json.dumps(payloads[key], ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()
        r714.r710.source.engine._write_immutable(path, raw)
    return paths


def preflight(root: Path = ROOT) -> dict[str, str]:
    payloads = preregistration_payloads(root)
    paths = {T_ID: root / T_PREREG.relative_to(ROOT), M_ID: root / M_PREREG.relative_to(ROOT)}
    return {research_id: _verify_frozen(paths[research_id], payload)
            for research_id, payload in payloads.items()}


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--design-check", action="store_true")
    group.add_argument("--schema-preflight", action="store_true")
    group.add_argument("--freeze-preregistration", action="store_true")
    group.add_argument("--preflight", action="store_true")
    group.add_argument("--run", action="store_true")
    args = parser.parse_args(argv)
    if args.run:
        raise SystemExit("R804 run is blocked pending research review, signed push, and remote digest verification.")
    if args.design_check or args.schema_preflight:
        print(json.dumps(design_check(ROOT), ensure_ascii=False, sort_keys=True))
        return
    if args.freeze_preregistration:
        paths = freeze_preregistrations(ROOT)
        print(json.dumps({"preregistrations": [path.relative_to(ROOT).as_posix() for path in paths]}, ensure_ascii=False))
        return
    print(json.dumps(preflight(ROOT), ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
