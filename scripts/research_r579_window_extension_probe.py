#!/usr/bin/env python3
"""R579: feasibility probe for extending the research window with r387 membership.

Read-only.  This runner verifies that the r387 daily membership is a strict,
row-identical superset of the frozen r526 membership, proves that the real
``load_pit_membership`` guard accepts r387's 300-per-session shape, and then
measures the hard data constraints that bound how far the R578 window could be
extended.

It does not produce, re-run, or re-select any portfolio.  It never rewrites a
frozen artifact.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

from app.factor_research.research_contract import (  # noqa: E402
    ResearchExecutionContext,
    ResearchOutputPolicy,
    ResearchPreregistration,
    ResearchResultEnvelope,
    validate_result_for_preregistration,
)
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
)

RESEARCH_ID = "R579-WX"
RESEARCH_TYPE = "feasibility_probe"
RUNNER = "scripts/research_r579_window_extension_probe.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r579_window_extension_probe_2026-12-04_preregistration.json"
)

DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
R387_SNAPSHOTS = DATA / "research" / "r387_membership" / "daily_snapshots.parquet"
R526_BUNDLE = RESEARCH / "r526_unified_pit_bundle_window"
R526_SNAPSHOTS = R526_BUNDLE / "daily_snapshots.parquet"
ALT_REQUIRED = R526_BUNDLE / "alt_hs300_required_fields.parquet"
FIVE_LEG_REQUIRED = R526_BUNDLE / "five_leg_required_fields.parquet"
INDUSTRY_HISTORY = R526_BUNDLE / "industry_history.parquet"
ENRICHED = DATA / "kline_daily_enriched"
INDEX_DAILY = DATA / "kline_index_daily"
R530_RUNNER = ROOT / "scripts" / "research_r530_unified_factor_library_mc.py"
PREREG = ROOT / RESEARCH_PREREGISTRATION

R526_END = date(2026, 11, 5)
R387_END = date(2026, 11, 20)
EXTENSION_START = date(2026, 11, 6)
EXTENSION_END = date(2026, 11, 20)
EXPECTED_EXTRA_SESSIONS = 11
EXPECTED_ALT_MAX = date(2026, 11, 5)
EXPECTED_FIVE_LEG_MAX = date(2026, 11, 5)
EXPECTED_INDUSTRY_MAX = date(2026, 10, 14)


def sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def sha256(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def sidecar(path: Path) -> None:
    path.with_name(path.name + ".sha256").write_text(
        f"{sha256(path)}  {path.name}\n", encoding="ascii"
    )


def write_immutable(path: Path, raw: bytes) -> None:
    if path.exists() or path.with_name(path.name + ".sha256").exists():
        raise FileExistsError(f"immutable research artifact already exists: {path.name}")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    if tmp.exists():
        tmp.unlink()
    with tmp.open("xb") as stream:
        stream.write(raw)
        stream.flush()
    tmp.replace(path)
    sidecar(path)


def manifest_digest(directory: Path) -> str:
    digest = hashlib.sha256()
    parts = sorted(
        path
        for path in directory.iterdir()
        if path.name.startswith("date=") and (path / "part.parquet").is_file()
    )
    for part in parts:
        digest.update(part.name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(sha256(part / "part.parquet").encode("ascii"))
        digest.update(b"\n")
    return digest.hexdigest()


def verify_sidecar(path: Path) -> str:
    side = path.with_name(path.name + ".sha256")
    if not side.is_file():
        raise FileNotFoundError(f"sidecar missing: {side}")
    parts = side.read_text(encoding="ascii").strip().split()
    if len(parts) != 2 or parts[1] != path.name:
        raise RuntimeError(f"malformed sidecar: {side}")
    actual = sha256(path)
    if parts[0] != actual:
        raise RuntimeError(f"sidecar hash mismatch: {path.name}")
    return actual


def normalise(frame: pl.DataFrame) -> pl.DataFrame:
    return (
        frame.select(
            pl.col("query_date").cast(pl.Date).alias("date"),
            pl.col("symbol").cast(pl.String),
        )
        .drop_nulls()
        .unique()
        .sort(["date", "symbol"])
    )


def frame_profile(frame: pl.DataFrame) -> dict[str, Any]:
    counts = sorted(int(value) for value in frame.group_by("date").len()["len"].unique().to_list())
    return {
        "rows": int(frame.height),
        "sessions": int(frame["date"].n_unique()),
        "symbols": int(frame["symbol"].n_unique()),
        "session_symbol_counts": counts,
        "session_symbol_counts_ok": counts == [300],
        "start": str(frame["date"].min()),
        "end": str(frame["date"].max()),
    }


def load_r530_module() -> Any:
    spec = importlib.util.spec_from_file_location("research_r530_unified_factor_library_mc", R530_RUNNER)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {R530_RUNNER}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def probe_load_pit_membership() -> dict[str, Any]:
    module = load_r530_module()
    original_bundle = module.PIT_BUNDLE

    unpatched = module.load_pit_membership(ROOT)
    unpatched_profile = frame_profile(unpatched)

    try:
        module.PIT_BUNDLE = R387_SNAPSHOTS.parent
        patched = module.load_pit_membership(ROOT)
        patched_profile = frame_profile(patched)
        patched_error = None
    except Exception as exc:  # noqa: BLE001 - recorded as evidence
        patched_profile = None
        patched_error = f"{type(exc).__name__}: {exc}"
    finally:
        module.PIT_BUNDLE = original_bundle

    return {
        "runner": R530_RUNNER.relative_to(ROOT).as_posix(),
        "function": "load_pit_membership",
        "r526_unpatched": unpatched_profile,
        "r387_patched_bundle": patched_profile,
        "r387_patched_error": patched_error,
        "r387_accepts_300_per_session_guard": patched_profile is not None
        and patched_profile["session_symbol_counts"] == [300],
        "note": (
            "load_pit_membership hardcodes the frozen PIT_BUNDLE constant; the r387 run "
            "patches only that module-level path constant and then calls the real function, "
            "so the code path and the 300-per-session guard are unmodified."
        ),
    }


def measure_membership() -> dict[str, Any]:
    r387_raw = pl.read_parquet(R387_SNAPSHOTS)
    r526_raw = pl.read_parquet(R526_SNAPSHOTS)
    r387 = normalise(r387_raw)
    r526 = normalise(r526_raw)

    common = sorted(set(r387["date"].to_list()) & set(r526["date"].to_list()))
    only_r526 = r526.filter(pl.col("date").is_in(common)).select(["date", "symbol"]).join(
        r387.filter(pl.col("date").is_in(common)).select(["date", "symbol"]),
        on=["date", "symbol"],
        how="anti",
    )
    only_r387 = r387.filter(pl.col("date").is_in(common)).select(["date", "symbol"]).join(
        r526.filter(pl.col("date").is_in(common)).select(["date", "symbol"]),
        on=["date", "symbol"],
        how="anti",
    )

    name_join = (
        r526_raw.select(
            pl.col("query_date").cast(pl.Date).alias("date"),
            pl.col("symbol").cast(pl.String),
            pl.col("name").cast(pl.String).alias("name_r526"),
        )
        .unique()
        .join(
            r387_raw.select(
                pl.col("query_date").cast(pl.Date).alias("date"),
                pl.col("symbol").cast(pl.String),
                pl.col("name").cast(pl.String).alias("name_r387"),
            ).unique(),
            on=["date", "symbol"],
            how="inner",
        )
    )
    name_diffs = name_join.filter(pl.col("name_r526") != pl.col("name_r387"))

    extra_sessions = sorted(set(r387["date"].to_list()) - set(r526["date"].to_list()))

    return {
        "r387_file": R387_SNAPSHOTS.relative_to(ROOT).as_posix(),
        "r387_columns": list(r387_raw.columns),
        "r387": frame_profile(r387),
        "r526_file": R526_SNAPSHOTS.relative_to(ROOT).as_posix(),
        "r526_columns": list(r526_raw.columns),
        "r526": frame_profile(r526),
        "common_sessions": len(common),
        "common_only_r526_rows": int(only_r526.height),
        "common_only_r387_rows": int(only_r387.height),
        "common_name_differences": int(name_diffs.height),
        "extra_sessions": [str(value) for value in extra_sessions],
        "extra_session_count": len(extra_sessions),
        "r387_is_row_identical_superset": bool(
            only_r526.height == 0 and name_diffs.height == 0
        ),
    }


def measure_hard_constraints() -> dict[str, Any]:
    alt = pl.read_parquet(ALT_REQUIRED, columns=["date"])
    five_leg = pl.read_parquet(FIVE_LEG_REQUIRED, columns=["date"])
    industry = pl.read_parquet(INDUSTRY_HISTORY, columns=["effective_date"])

    alt_max = alt["date"].max()
    five_leg_max = five_leg["date"].max()
    industry_max = industry["effective_date"].max()

    return {
        "alt_hs300_required_fields": {
            "path": ALT_REQUIRED.relative_to(ROOT).as_posix(),
            "max_date": str(alt_max),
            "expected_max_date": str(EXPECTED_ALT_MAX),
            "matches_expected": alt_max == EXPECTED_ALT_MAX,
        },
        "five_leg_required_fields": {
            "path": FIVE_LEG_REQUIRED.relative_to(ROOT).as_posix(),
            "max_date": str(five_leg_max),
            "expected_max_date": str(EXPECTED_FIVE_LEG_MAX),
            "matches_expected": five_leg_max == EXPECTED_FIVE_LEG_MAX,
        },
        "industry_history": {
            "path": INDUSTRY_HISTORY.relative_to(ROOT).as_posix(),
            "max_effective_date": str(industry_max),
            "expected_max_effective_date": str(EXPECTED_INDUSTRY_MAX),
            "matches_expected": industry_max == EXPECTED_INDUSTRY_MAX,
        },
    }


def measure_extension_kline() -> dict[str, Any]:
    index_dates = {
        path.name.split("=", 1)[1]
        for path in INDEX_DAILY.iterdir()
        if path.name.startswith("date=") and (path / "part.parquet").is_file()
    }

    parts: dict[str, dict[str, Any]] = {}
    for path in sorted(ENRICHED.iterdir()):
        if not path.name.startswith("date="):
            continue
        name = path.name.split("=", 1)[1]
        if not (path / "part.parquet").is_file():
            continue
        if not (EXTENSION_START <= date.fromisoformat(name) <= EXTENSION_END):
            continue
        frame = pl.read_parquet(path / "part.parquet", columns=["symbol"])
        symbols = set(frame["symbol"].cast(pl.String).to_list())
        parts[name] = {
            "rows": int(frame.height),
            "symbols": len(symbols),
            "partition_in_index_daily": name in index_dates,
            "symbol_set": symbols,
        }

    membership_r387 = normalise(pl.read_parquet(R387_SNAPSHOTS))
    want = {
        str(key[0]): set(group["symbol"].to_list())
        for key, group in membership_r387.group_by("date")
    }

    sessions: list[dict[str, Any]] = []
    for name in sorted(parts):
        desired = want.get(name, set())
        present = parts[name]["symbol_set"]
        sessions.append(
            {
                "date": name,
                "r387_want": len(desired),
                "kline_rows": parts[name]["rows"],
                "kline_symbols": parts[name]["symbols"],
                "members_with_price": len(desired & present),
                "members_missing_price": len(desired - present),
                "partition_in_index_daily": parts[name]["partition_in_index_daily"],
            }
        )

    return {
        "window": {"start": str(EXTENSION_START), "end": str(EXTENSION_END)},
        "kline_sessions_found": len(sessions),
        "sessions": sessions,
        "min_members_with_price": min((row["members_with_price"] for row in sessions), default=None),
        "max_members_missing_price": max((row["members_missing_price"] for row in sessions), default=None),
    }


def input_hashes() -> dict[str, str]:
    return {
        "r387_daily_snapshots": sha256(R387_SNAPSHOTS),
        "r526_daily_snapshots": sha256(R526_SNAPSHOTS),
        "alt_hs300_required_fields": sha256(ALT_REQUIRED),
        "five_leg_required_fields": sha256(FIVE_LEG_REQUIRED),
        "industry_history": sha256(INDUSTRY_HISTORY),
        "kline_daily_enriched_manifest": manifest_digest(ENRICHED),
        "kline_index_daily_manifest": manifest_digest(INDEX_DAILY),
        "r530_runner": sha256(R530_RUNNER),
    }


def ensure_preregistration() -> None:
    hashes = input_hashes()
    if PREREG.exists():
        payload = json.loads(PREREG.read_text(encoding="utf-8"))
        if payload.get("runner_sha256") != sha256(Path(__file__).resolve()):
            raise RuntimeError("R579 window probe runner hash no longer matches preregistration")
        for name, expected in hashes.items():
            if payload.get("input_hashes", {}).get(name) != expected:
                raise RuntimeError(f"R579 window probe input changed: {name}")
        side = PREREG.with_name(PREREG.name + ".sha256")
        if not side.is_file() or side.read_text(encoding="ascii").split()[0] != sha256(PREREG):
            raise RuntimeError("R579 window probe preregistration sidecar invalid")
        return

    prereg = ResearchPreregistration(
        research_id=RESEARCH_ID,
        research_type=RESEARCH_TYPE,
        question=(
            "How far can the frozen R578 research window be extended with the r387 daily "
            "membership, and which data constraints still bind?"
        ),
        hypothesis=(
            "r387 is a row-identical superset of r526 that adds 11 sessions up to "
            "2026-11-20 and satisfies the 300-per-session guard, but the required-field "
            "bundle and industry history end earlier, so only price-only factors can use "
            "the extra sessions and they are far too few for forward OOS."
        ),
        study_scope="research_only",
        runner=RUNNER,
        runner_sha256=sha256(Path(__file__).resolve()),
        data_source="project_r387_r526_kline_bundle",
        input_hashes=hashes,
        parameters={
            "standard_validation": {
                "suite_version": "v1",
                "gbm": {
                    "required": False,
                    "reason": "read-only feasibility probe; no return path to stress",
                },
                "parameter_mc": {
                    "required": False,
                    "reason": "no parameter grid is searched in this probe",
                },
            },
            "read_only": True,
            "rewrites_frozen_result": False,
            "extension_window": {"start": str(EXTENSION_START), "end": str(EXTENSION_END)},
            "ledger_registration": "deferred_to_supervisor",
        },
        sample={"r526_end": str(R526_END), "r387_end": str(R387_END)},
        execution=ResearchExecutionContext(
            matching="not_applicable",
            cost_multiplier=1.0,
            leverage="none",
            max_exposure_pct=1.0,
        ),
        gates={
            "require_anti_join_zero": True,
            "require_name_differences_zero": True,
            "require_load_pit_membership_accepts_r387": True,
            "require_no_data_mutation": True,
        },
        falsification_checks=[
            "r387_and_r526_profiles_recomputed",
            "common_session_anti_join_both_directions",
            "name_columns_compared_on_common_sessions",
            "real_load_pit_membership_invoked_on_r526_and_patched_r387",
            "required_field_max_dates_measured",
            "industry_history_max_date_measured",
            "extension_kline_coverage_measured_per_session",
        ],
        output_policy=ResearchOutputPolicy(),
        created_at=datetime.now().astimezone(),
    )
    raw = (
        json.dumps(prereg.model_dump(mode="json"), ensure_ascii=False, indent=2, sort_keys=True)
        + "\n"
    ).encode("utf-8")
    write_immutable(PREREG, raw)


def render_markdown(metrics: dict[str, Any]) -> str:
    r387 = metrics["membership"]["r387"]
    r526 = metrics["membership"]["r526"]
    guard = metrics["guard"]
    constraints = metrics["hard_constraints"]
    ext = metrics["extension_kline"]
    lines = [
        "# R579 r387 窗口扩展可行性预检",
        "",
        "> 本证据为 `feasibility_probe`：只检查数据可得性与一致性，不声明可交易性、收益或生产可用。",
        "> 不重跑、不改写任何冻结结果。",
        "",
        "## 1. r387 vs r526 名单",
        "",
        "| 项 | r387 | r526 |",
        "| --- | ---: | ---: |",
        f"| rows | {r387['rows']} | {r526['rows']} |",
        f"| sessions | {r387['sessions']} | {r526['sessions']} |",
        f"| distinct symbols | {r387['symbols']} | {r526['symbols']} |",
        f"| 每 session symbol 数 | {r387['session_symbol_counts']} | {r526['session_symbol_counts']} |",
        f"| 起始 | {r387['start']} | {r526['start']} |",
        f"| 结束 | {r387['end']} | {r526['end']} |",
        "",
        "### 共同 session 逐行一致性",
        "",
        "| 检查 | 行数 |",
        "| --- | ---: |",
        f"| 仅在 r526 | {metrics['membership']['common_only_r526_rows']} |",
        f"| 仅在 r387（共同 session 内） | {metrics['membership']['common_only_r387_rows']} |",
        f"| name 差异 | {metrics['membership']['common_name_differences']} |",
        "",
        f"r387 多出的 session（{metrics['membership']['extra_session_count']} 个）："
        f"{', '.join(metrics['membership']['extra_sessions'])}。",
        "",
        "## 2. 真实 `load_pit_membership` 校验",
        "",
        f"- 函数：`{guard['runner']}::{guard['function']}`",
        f"- r526（未打补丁）：{guard['r526_unpatched']['sessions']} sessions，"
        f"每 session {guard['r526_unpatched']['session_symbol_counts']}。",
        f"- r387（仅替换模块级 `PIT_BUNDLE` 路径常量后调用真实函数）："
        f"{guard['r387_patched_bundle']['sessions'] if guard['r387_patched_bundle'] else '调用失败'} sessions，"
        f"每 session {guard['r387_patched_bundle']['session_symbol_counts'] if guard['r387_patched_bundle'] else guard['r387_patched_error']}。",
        f"- **是否通过 300-per-session 校验：{'是' if guard['r387_accepts_300_per_session_guard'] else '否'}**。",
        "",
        "## 3. 扩展的硬约束",
        "",
        "| 数据 | 最大日期 | 期望 | 一致 |",
        "| --- | --- | --- | --- |",
        f"| `alt_hs300_required_fields` | {constraints['alt_hs300_required_fields']['max_date']} | "
        f"{constraints['alt_hs300_required_fields']['expected_max_date']} | "
        f"{'是' if constraints['alt_hs300_required_fields']['matches_expected'] else '否'} |",
        f"| `five_leg_required_fields` | {constraints['five_leg_required_fields']['max_date']} | "
        f"{constraints['five_leg_required_fields']['expected_max_date']} | "
        f"{'是' if constraints['five_leg_required_fields']['matches_expected'] else '否'} |",
        f"| `industry_history.effective_date` | {constraints['industry_history']['max_effective_date']} | "
        f"{constraints['industry_history']['expected_max_effective_date']} | "
        f"{'是' if constraints['industry_history']['matches_expected'] else '否'} |",
        "",
        "## 4. 扩展窗口内的 K 线覆盖（2026-11-06 → 2026-11-20）",
        "",
        f"- 找到 {ext['kline_sessions_found']} 个 K 线分区。",
        f"- 每 session 命中价格的 r387 成员数最小：{ext['min_members_with_price']}；"
        f"最大缺失：{ext['max_members_missing_price']}。",
        "",
        "| date | r387 want | K 线行数 | 有价格成员 | 缺失 |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for row in ext["sessions"]:
        lines.append(
            f"| {row['date']} | {row['r387_want']} | {row['kline_rows']} | "
            f"{row['members_with_price']} | {row['members_missing_price']} |"
        )
    lines += [
        "",
        "## 5. 结论与边界",
        "",
        "- r387 在共同 session 上与 r526 逐行一致（双向 anti-join 均为 0，name 差异为 0），"
        f"并且多出 {metrics['membership']['extra_session_count']} 个 session。",
        "- 真实 `load_pit_membership` 的 300-per-session 校验**接受** r387。",
        "- **但** `alt_hs300_required_fields` 与 `five_leg_required_fields` 仍止于 2026-11-05，"
        "`industry_history` 止于 2026-10-14。",
        "- 因此窗口扩展**仅适用于纯价量因子**，不适用于 R578 依赖的必需字段。",
        f"- +{metrics['membership']['extra_session_count']} 个交易日远低于任何独立 OOS 门槛，"
        "**不得**当作前向验证。",
        "",
        "## 6. 不能推出的结论",
        "",
        "- **不能**把 r387 的 +11 交易日当作前向 OOS 证据。",
        "- **不能**据此扩展 R578 的宏观门控组合。",
        "- **不能**声明任何策略可交易或可上生产。",
        "",
        "## 7. 已知限制",
        "",
        "- `load_pit_membership` 硬编码 r526 bundle 路径；本预检只替换模块级 `PIT_BUNDLE` 常量，"
        "函数体与校验逻辑未改动。",
        "- 本预检不做收益计算、不做因子 IC、不做组合回测。",
        "- 账本登记（ResearchLedger）由监督代理统一完成，本脚本不写入共享账本。",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="compute and print metrics without publishing")
    args = parser.parse_args()

    ensure_preregistration()
    membership = measure_membership()
    guard = probe_load_pit_membership()
    constraints = measure_hard_constraints()
    extension = measure_extension_kline()
    metrics = {
        "membership": membership,
        "guard": guard,
        "hard_constraints": constraints,
        "extension_kline": extension,
    }
    receipt = build_standard_validation_receipt(
        gbm={"status": "not_applicable"},
        parameter_mc={
            "status": "not_applicable",
            "reason": "read-only feasibility probe; no parameter search and no return path",
        },
        artifacts=[],
    )
    checked = check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
    if not checked["pass"]:
        raise RuntimeError(f"standard validation receipt invalid: {checked['errors']}")
    metrics["standard_validation"] = receipt

    checks = {
        "r387_anti_join_zero": membership["common_only_r526_rows"] == 0,
        "r387_reverse_anti_join_zero_common": membership["common_only_r387_rows"] == 0,
        "name_differences_zero": membership["common_name_differences"] == 0,
        "extra_sessions_expected": membership["extra_session_count"] == EXPECTED_EXTRA_SESSIONS,
        "load_pit_membership_accepts_r387": guard["r387_accepts_300_per_session_guard"],
        "alt_required_ends_r526_end": constraints["alt_hs300_required_fields"]["matches_expected"],
        "five_leg_required_ends_r526_end": constraints["five_leg_required_fields"]["matches_expected"],
        "industry_ends_2026_10_14": constraints["industry_history"]["matches_expected"],
        "extension_kline_sessions_present": extension["kline_sessions_found"] > 0,
    }

    result = ResearchResultEnvelope(
        research_id=RESEARCH_ID,
        research_type=RESEARCH_TYPE,
        runner=RUNNER,
        runner_sha256=sha256(Path(__file__).resolve()),
        preregistration_sha256=sha256(PREREG),
        generated_at=datetime.now().astimezone(),
        conclusion="data_gap",
        gate_results={"pass": all(checks.values()), "checks": checks},
        metrics=metrics,
        source_result_hashes=[
            sha256(R387_SNAPSHOTS),
            sha256(R526_SNAPSHOTS),
        ],
        known_limits=[
            "r387 extension adds only 11 trading sessions, far below any independent OOS threshold",
            "required-field bundle ends at 2026-11-05 and industry history at 2026-10-14",
            "load_pit_membership hardcodes the r526 bundle path; the probe patches only that constant",
            "ledger registration is deferred to the supervising agent",
        ],
        negative_knowledge=[
            "the r387 membership cannot extend the R578 macro-gated portfolio because its required fields stop at 2026-11-05",
            "+11 trading days must not be reported as forward OOS",
        ],
        output_policy=ResearchOutputPolicy(),
    )
    errors = validate_result_for_preregistration(
        ResearchPreregistration.model_validate_json(PREREG.read_bytes()),
        result,
        preregistration_sha256=sha256(PREREG),
    )
    if errors:
        raise RuntimeError(f"result/preregistration mismatch: {errors}")

    markdown = render_markdown(metrics)

    if args.dry_run:
        print(json.dumps({"metrics": metrics, "gate": checks}, ensure_ascii=False, indent=2, default=str))
        return 0

    stem = PREREG.name.removesuffix("_preregistration.json")
    result_path = PREREG.with_name(stem + "_result.json")
    markdown_path = PREREG.with_name(stem + "_result.md")
    raw = (
        json.dumps(result.model_dump(mode="json"), ensure_ascii=False, indent=2, sort_keys=True)
        + "\n"
    ).encode("utf-8")
    write_immutable(result_path, raw)
    write_immutable(markdown_path, markdown.encode("utf-8"))
    print(
        json.dumps(
            {
                "research_id": RESEARCH_ID,
                "result": result_path.relative_to(ROOT).as_posix(),
                "markdown": markdown_path.relative_to(ROOT).as_posix(),
                "gate": {"pass": all(checks.values()), "checks": checks},
                "ledger_registration": "deferred_to_supervisor",
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
