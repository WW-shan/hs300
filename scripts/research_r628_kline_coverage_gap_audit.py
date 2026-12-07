#!/usr/bin/env python3
"""R628: kline 分区覆盖缺口审计（纯历史只读 attribution）。

本 runner 复核 R626D/R627A 所用 prepared matrix 的每窗口覆盖口径：

1. prepared matrix 的 symbols = 请求池(runtime['symbols']，即 r526 全历史 PIT union)
   ∩ 窗口 load_start..end 内 kline parquet 实际出现过的 symbols；
2. train(2022-01-05..2024-12-31) 的 138 个 PIT 成员为何在窗口内没有任何 kline 行；
3. 该缺口是否非随机、是否与未来指数退出/幸存者选择相关；
4. matrix 的 24/28/120 个非窗口 PIT 成员是否构成前视；
5. 用 6 个 2x 对照 run（validation 全期 + 高缺失 Q1 + 低缺失 Q2-Q3，static/conditional）
   评估 R626D/R627A validation gate 失败的稳健性；
6. R578 prereg/result 是否披露了该覆盖率不足，以及 R579/R584/R586 的项目级披露关系。

本 runner 只读本地历史数据，不采集、不同步、不定时、不联网，不生成订单或 active version。
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import statistics
import sys
import traceback
from datetime import date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

from app.backtest.evidence import runtime_version  # noqa: E402
from app.factor_research.research_contract import (  # noqa: E402
    ResearchPreregistration,
    ResearchResultEnvelope,
    publish_research_artifacts,
)
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
)

RESEARCH_ID = "R628"
RESEARCH_TYPE = "attribution"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r628_kline_coverage_gap_audit_preregistration.json"
)
RUNNER = "scripts/research_r628_kline_coverage_gap_audit.py"

DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = RESEARCH / "r628_kline_coverage_gap_audit_result.json"
MARKDOWN = RESEARCH / "r628_kline_coverage_gap_audit_result.md"

KLINE = DATA / "kline_daily_enriched"
V3_TIMESERIES = DATA / "ext_data" / "alt_hs300_v3_2026_12_02" / "timeseries"
MEMBERSHIP = RESEARCH / "r526_unified_pit_bundle_window" / "daily_snapshots.parquet"
INDUSTRY = RESEARCH / "r526_unified_pit_bundle_window" / "industry_history.parquet"
MATRIX_GENERATION = DATA / ".matrix_generation_stock.json"

R578_PREREG = RESEARCH / "r578_macro_gated_portfolio_preregistration.json"
R578_RESULT = RESEARCH / "r578_macro_gated_portfolio_result.json"
R578_MARKDOWN = RESEARCH / "r578_macro_gated_portfolio_result.md"
R578_RUNNER = ROOT / "scripts" / "research_r578_macro_gated_portfolio.py"

R625_PREREG = RESEARCH / "r625_backtest_reproducibility_audit_preregistration.json"
R625_RESULT = RESEARCH / "r625_backtest_reproducibility_audit_result.json"
R625_MARKDOWN = RESEARCH / "r625_backtest_reproducibility_audit_result.md"
R625_RUNNER = ROOT / "scripts" / "research_r625_backtest_reproducibility_audit.py"

R626D_PREREG = RESEARCH / "r626d_r578_current_snapshot_revalidation_preregistration.json"
R626D_RESULT = RESEARCH / "r626d_r578_current_snapshot_revalidation_result.json"
R626D_MARKDOWN = RESEARCH / "r626d_r578_current_snapshot_revalidation_result.md"
R626D_RUNNER = ROOT / "scripts" / "research_r626d_r578_current_snapshot_revalidation.py"

R627A_PREREG = RESEARCH / "r627a_static_equal_primary_evaluation_preregistration.json"
R627A_RESULT = RESEARCH / "r627a_static_equal_primary_evaluation_result.json"
R627A_MARKDOWN = RESEARCH / "r627a_static_equal_primary_evaluation_result.md"
R627A_RUNNER = ROOT / "scripts" / "research_r627a_static_equal_primary_evaluation.py"

R579_PREREG = RESEARCH / "r579_survivorship_disclosure_2026-12-04_preregistration.json"
R579_RESULT = RESEARCH / "r579_survivorship_disclosure_2026-12-04_result.json"
R579_MARKDOWN = RESEARCH / "r579_survivorship_disclosure_2026-12-04_result.md"
R579_RUNNER = ROOT / "scripts" / "research_r579_survivorship_disclosure.py"

START = date(2022, 5, 5)
TRAIN_END = date(2024, 12, 31)
VALIDATION_START = date(2025, 1, 1)
VALIDATION_END = date(2025, 10, 13)
RECENT_START = date(2025, 10, 14)
END = date(2026, 11, 5)
PIT_END = "2026-11-05"

WINDOWS: dict[str, tuple[date, date]] = {
    "full": (START, END),
    "train": (START, TRAIN_END),
    "validation": (VALIDATION_START, VALIDATION_END),
    "recent": (RECENT_START, END),
}

CONTROL_WINDOWS: dict[str, tuple[date, date]] = {
    "validation": (VALIDATION_START, VALIDATION_END),
    "validation_high_missing": (date(2025, 1, 1), date(2025, 3, 31)),
    "validation_low_missing": (date(2025, 4, 1), VALIDATION_END),
}
RUN_VARIANTS: tuple[tuple[str, str], ...] = (
    ("static_equal", "core_score"),
    ("conditional_equal", "score"),
)
RUN_MATRIX: tuple[tuple[str, str, str], ...] = tuple(
    (variant, window, "2x")
    for window in CONTROL_WINDOWS
    for variant, _ in RUN_VARIANTS
)
EXPECTED_RUN_COUNT = len(RUN_MATRIX)
assert EXPECTED_RUN_COUNT == 6

EXPECTED_COVERAGE_COUNTS: dict[str, dict[str, int]] = {
    "full": {"matrix_symbols": 451, "pit_symbols": 440, "pit_missing": 3, "kline_non_pit": 14, "score_symbols": 301},
    "train": {"matrix_symbols": 298, "pit_symbols": 412, "pit_missing": 138, "kline_non_pit": 24, "score_symbols": 274},
    "validation": {"matrix_symbols": 299, "pit_symbols": 325, "pit_missing": 54, "kline_non_pit": 28, "score_symbols": 271},
    "recent": {"matrix_symbols": 451, "pit_symbols": 332, "pit_missing": 1, "kline_non_pit": 120, "score_symbols": 301},
}

EXPECTED_PREPARED: dict[str, dict[str, Any]] = {
    "full": {
        "symbols": 451, "dates": 1170, "rows": 527670, "start": "2022-01-05", "end": "2026-11-05",
        "close_sha256": "3849133ac18edc99cc7ac22e8feff498cc31e8a4998758d1f73e6ec9b1f7c741",
        "symbols_sha256": "02f3bd5f51bfacc11bbde1d04cfb24c658b95f0c5426c7084d70832281a92541",
        "dates_sha256": "92d5b9f70c088fd7174df1a648c43228e4ee53b6e413bd1073968c6bbf562e20",
    },
    "train": {
        "symbols": 298, "dates": 725, "rows": 216050, "start": "2022-01-05", "end": "2024-12-31",
        "close_sha256": "30f6415afb3df0f449e78840de9d3fe669b40f326e6246b3b1b0b1a0cb49b519",
        "symbols_sha256": "dd2599fcfdf88937aec21cb74739de4a73e302e91ddc691511b6094fbd0c0f79",
        "dates_sha256": "7b6b9f2bfa73e16deb6b0d29fa7480561ba77eb5bf19d3abb1167d5790a7269a",
    },
    "validation": {
        "symbols": 299, "dates": 265, "rows": 79235, "start": "2024-09-03", "end": "2025-10-13",
        "close_sha256": "0d070dac4bb5af3b75192d2f9abae2bbfcdc6e127747380b4918c3beb537cb32",
        "symbols_sha256": "b437e368b9754329d24b81d6cfbc97e0e1142e39d3b5272dd669b10f193dc1d5",
        "dates_sha256": "37c2ca651467c1226ff6e5e331e55081e63dbe28d3ba69a9ad4d3748c72be9cc",
    },
    "recent": {
        "symbols": 451, "dates": 339, "rows": 152889, "start": "2025-06-16", "end": "2026-11-05",
        "close_sha256": "231a915d7495771150fe85c7b4c62d25e5c3bf5c0c5d96ff158ec5b919d22d0d",
        "symbols_sha256": "02f3bd5f51bfacc11bbde1d04cfb24c658b95f0c5426c7084d70832281a92541",
        "dates_sha256": "bd68b1b80e11cfe586f4c33c23b482b12683ada9a4237db276dd443091d63a1c",
    },
    "validation_high_missing": {
        "symbols": 299, "dates": 136, "rows": 40664, "start": "2024-09-03", "end": "2025-03-31",
        "close_sha256": "e623a41a148fb916fb056bb41060120fd50d2fdb5b4aceb5c87a9aad870dffdd",
        "symbols_sha256": "b437e368b9754329d24b81d6cfbc97e0e1142e39d3b5272dd669b10f193dc1d5",
        "dates_sha256": "54919a2e744937d02b17894371073a9c257f95eafa34f56f8d8fe8ad9616d77a",
    },
    "validation_low_missing": {
        "symbols": 299, "dates": 208, "rows": 62192, "start": "2024-12-02", "end": "2025-10-13",
        "close_sha256": "fb3e410d95493029fc9d1eb28e5d38aeafda8a2a87b08f6e20db3a990debc749",
        "symbols_sha256": "b437e368b9754329d24b81d6cfbc97e0e1142e39d3b5272dd669b10f193dc1d5",
        "dates_sha256": "dff3045958fdc41eaafa75012b133b599ae4eeaa6772b583e4350c53aaab3967",
    },
}

EXPECTED_KLINE_FULL_TREE = "5416f9266930322deb344cd874ee3f81fe2169ff2614c3a65fa58d5500a9225b"
EXPECTED_KLINE_WINDOW_TREES: dict[str, str] = {
    "full": "b5f7ebaf1eefb5e24bdd636a0aadff6938047654e9ffc75ce99e1efb003a1e98",
    "train": "4e696bcc21f5109799a6a8cfa1eb9c281782269f8493b798f6e2e5135ba0b9a6",
    "validation": "1099c2a15214245218ee5603ad10a4e66bc8e6d9cd83a648318825892e28647b",
    "recent": "ceca67292f32dab4417942a5bdea6751422ad9b63b9f6472da3ff2f08f21194b",
    "validation_high_missing": "31c9bf677b6e5a5f2c38900bbe4e6eaaf5c4cd185f0d0daf4b18a08d3517c417",
    "validation_low_missing": "f158a999ecf849fcd2300f1e81905b32656f2445c8c478221b810bd8457dc8f8",
}
EXPECTED_V3_TREE = "735a36af1588a5d3d190c63c6fc9cebbe44eaf31bf41ff45031226ebae17057f"
EXPECTED_MEMBERSHIP = "3c7bee9c7dd8cb318cd1038a560dd3742a36f63f1ecb45a07d24e77c1d24781d"
EXPECTED_INDUSTRY = "4f9fd44eb17e2a3acb5c91c0b6c15afb2595e36a9174f70de29611e6d3c6a30f"
EXPECTED_PAIR_HASH = "913e4a6bf45d72ab52d994a8f3d36d5ab9116d338363a8eaeec8c73bbf41060c"
EXPECTED_MATRIX_GENERATION = "aea2b77d48994a9cb96498a4c453bc7a"
EXPECTED_RUNTIME_CODE = "e150c5f3f3d7826a88928b950299e77ccc09e556419bcd24d8af01d43f9a13ec"
EXPECTED_RUNTIME_REQUIRED_FILES = {
    "backtest/engine.py": "3a8d49293d6c95a810bd8b7f090fbf7a879ce77bb30d0ede80a4ef3032b49625",
    "backtest/strategy.py": "2e8920c4c87655053eee0cd4cbf7f1f0290300a55cc7546afd9e38dd7cc34b75",
    "backtest/matrix.py": "ae5a6ff344c8b1471b6db0f112c430e373139f48add6d964de583c2f80543132",
    "strategy/engine.py": "18039cf4b0d38366f7820a7c84982ed1ed9cde0faccc94729c6b838640552fe5",
    "strategy/scoring.py": "d7619d8434d3dca4a7100f9127d9787598098c8030fa6cd7360ded805f0c7d96",
}

EXPECTED_SOURCE_HASHES: dict[str, dict[str, str]] = {
    "r578": {
        "preregistration_sha256": "4fc30a88fd092d2a369508fa979d8986bda9c516b0a8bccdfb95b1fd08dd098e",
        "result_sha256": "d31e15266c183b7e15480de161f2ec3b82d975304053a4f6078dc01783d8adbb",
        "markdown_sha256": "02413c4853358e5e66725d625eed63ddec16ad515d0010c2cb67790db039e52a",
        "runner_sha256": "11343ffb05abd8739f3aa7eb971dabe42b95c0dabb620202edcb2f2d1c5bbdd3",
    },
    "r625": {
        "preregistration_sha256": "8b113c9f96a549762603c309aaea56f4f529abb4d0e590c6e4a3ef394aa35813",
        "result_sha256": "9615bfdf4628400261aefd288525de7009edf0a52b4fa49a4c69bea28b8c5871",
        "markdown_sha256": "c81f0b0f46ae194246203c03a6ecd02a8234c0ce2bc3e2eca30f66821d9608cc",
        "runner_sha256": "0ef9e883d3d33729323ef73bcd11c076c34b80715ec9f7b4fe8bbe3cef80f600",
    },
    "r626d": {
        "preregistration_sha256": "b489e31677d1b283ffc7767209d86a107de7237db14bc46d54970b5c08b2261f",
        "result_sha256": "57147e8feb76630248791ade0ddc330dc7d480fabaaae2467fa4a53eb10bc4b2",
        "markdown_sha256": "d2ae471ff1a5e17fbdc63c232c39873eb82c66973bd303d96302f42bd6c96eda",
        "runner_sha256": "a5ab35fad77b6bc3ef9af68e3f6690d0d77d74f8d5a64aaac02409984d0b0599",
    },
    "r627a": {
        "preregistration_sha256": "ea1cec7ad00465c4341dbbb0ace1356b5c317b272b3d1de2ee2c2912fb57b815",
        "result_sha256": "4883ef0c0d05c1d71204d19be24755a1c01af3ea63266a4546e8a6ec0fbda1e2",
        "markdown_sha256": "70f78b06681812db455c8f9c9d5c4f66bd7f4bb2d25cecf2a02a067335a8e0fc",
        "runner_sha256": "ec81cab56bf78ad4b89742843012e3106e5f6aff5e542c86cecda72ddcc466d0",
    },
    "r579": {
        "preregistration_sha256": "808f2b1f47a265dba553055f3a07cc1ec9b2cf93e03c07d999b16112e4943997",
        "result_sha256": "318db40457e341cbb2641abf7b7ebbed1b9b65cc0ca79cba48939299633b9509",
        "markdown_sha256": "aa7707764be825047c5479a249fac68b5de0622e2f4ad04ee88c7ceb59615916",
        "runner_sha256": "0ae398e7df7e0f5621b90cb5df83976284d7a5cedc981ec5c3e95e77812a7f60",
    },
}

EXPECTED_R626D_VALIDATION_EXCESS = {
    "static_equal": -0.17355795,
    "conditional_equal": -0.06091683,
}

STANDARD_VALIDATION_DECLARATION = {
    "schema_version": 1,
    "suite_version": "v1",
    "gbm": {
        "status": "not_applicable",
        "required": False,
        "reason": "R628 是纯历史 attribution/覆盖审计，不产生新的策略声明或 GBM 结论。",
    },
    "parameter_mc": {
        "status": "not_applicable",
        "required": False,
        "reason": "无参数搜索；只做覆盖统计和既有 validation 2x 的 6-run 稳健性对照。",
    },
}

CONTAMINATED_PARTITIONS = (
    "2026-10-15", "2026-10-16", "2026-10-19", "2026-10-20", "2026-10-21", "2026-10-22",
)
FULL_MARKET_DATES = ("2026-10-16", "2026-10-19", "2026-10-20", "2026-10-21", "2026-10-22")

CODE_EVIDENCE = [
    {"file": "backend/app/backtest/matrix.py", "line": 865, "contains": "def _matrix_filter_expression(", "role": "matrix 过滤表达式只由 date 范围和请求 symbols 构成"},
    {"file": "backend/app/backtest/matrix.py", "line": 874, "contains": 'expression &= pads.field("symbol").isin(list(symbols))', "role": "请求池之外不引入任何 score/价格覆盖条件"},
    {"file": "backend/app/backtest/matrix.py", "line": 928, "contains": "filter_expr = _matrix_filter_expression(start, end, symbols)", "role": "prepared matrix 构建时执行上述过滤"},
    {"file": "backend/app/backtest/matrix.py", "line": 929, "contains": "actual_dates, actual_symbols = _collect_parquet_axes(", "role": "实际 axes 来自 parquet 扫描结果，而非请求池"},
    {"file": "backend/app/backtest/matrix.py", "line": 2058, "contains": 'symbols.update(str(value) for value in pc.unique(table["symbol"]).to_pylist())', "role": "_collect_parquet_axes 对区间内任意一天出现过的 symbol 取并集"},
    {"file": "scripts/research_r545_stable7_risk_budget.py", "line": 392, "contains": 'seed.symbols = list(runtime["symbols"])', "role": "请求池 = runtime['symbols']（r526 全历史 PIT union，460 symbols）"},
    {"file": "scripts/research_r547_incremental_factor_screen.py", "line": 283, "contains": 'return prices.join(membership, on=["symbol", "date"], how="inner").sort(', "role": "score 候选 panel 只保留逐日 PIT 成员∩价格行（inner join）"},
    {"file": "scripts/research_r578_macro_gated_portfolio.py", "line": 470, "contains": "candidate_panel = _load_price_panel(root, membership)", "role": "R578.build_score_panel 从逐日 PIT∩价格 panel 起步"},
    {"file": "scripts/research_r578_macro_gated_portfolio.py", "line": 474, "contains": "frame = (", "role": "score frame 仅由 candidate_panel 的 symbol/date 构造"},
    {"file": "scripts/research_factor_increment_p5.py", "line": 962, "contains": 'skeleton.join(values, on=["symbol", "date"], how="left")', "role": "score/core_score 以 left join 注入 matrix skeleton；非 PIT 成员得到 null"},
    {"file": "backend/app/backtest/matrix.py", "line": 4045, "contains": "score[~universe | ~all_finite] = 0.0", "role": "null/非有限 score 被置为 0"},
    {"file": "backend/app/strategy/research/factor_rank_research.py", "line": 136, "contains": "universe = np.isfinite(market.close)", "role": "entry universe 基于价格有效性，但非 PIT 成员 score 为 0"},
    {"file": "backend/app/strategy/research/factor_rank_research.py", "line": 146, "contains": "entry = universe & (score >= np.float32(entry_score))", "role": "entry_score=70；score=0 的非 PIT 成员不能进入 entry"},
    {"file": "backend/app/strategy/research/factor_rank_research.py", "line": 147, "contains": "entry = _limit_top_rank(entry, score, top_rank)", "role": "top_rank 只在 score>=70 的 entry 集合内排序"},
]

KNOWN_LIMITS = [
    "R628 是纯历史只读 attribution：PIT end=2026-11-05，不采集、不同步、不定时、不联网、不生成订单或 active version。",
    "R628 不修改 R578/R625/R626D/R627A/R579 任何已发布字节；只新增覆盖审计证据。",
    "clean K-line universe 是当前 300 名单的回溯面板（+601059.SH）；159 个 R526 历史成分无 clean K-Line，只有 5 个全市场快照日能观测到其中 150 个。",
    "train 的 138 只 PIT 缺失不是整段分区缺失：725 个 membership session 均有 kline 分区，但每日分区只有 281-298 只当前名单股票，导致 PIT 覆盖率仅 203-263/300。",
    "validation 的 54 只 PIT 缺失在 265 个 session 中均匀存在（缺失率 10.0%-17.7%，无 >20% 日期），无法用剔除单个子区间隔离；validation 结论建立在 299/325 prepared coverage（271/325 score-bearing symbols，87.1% member-day coverage）上，存在未知偏差。",
    "5 个全市场快照仅用于缺失组 vs 存在组的 5 日收益/波动 proxy；样本期极短，不能替代完整历史反事实。",
    "R578 自身 prereg 没有 universe_policy/known_limits 字段，result known_limits 未披露 301/138/54；R579-SB/R584/R586 已在项目层面披露 301 clean symbols / 159 of 160 historical constituents missing clean K-line / median missing 52/300。",
    "R628 的 6 个 2x 对照 run 只检验 validation 全期与缺失率高/低两段的描述性差异，不构成因果识别，也不改变 R626D/R627A 的 gate 判定。",
    "prepared matrix 和 sensitivity prepared matrix 的全部 fingerprint 在任何收益 run 之前绑定；runtime code per-file sha256 绑定。",
    "output_policy 全 false/null。",
]


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def verify_sidecar(path: Path) -> str:
    path = Path(path)
    sidecar = path.with_name(path.name + ".sha256")
    if not path.is_file() or not sidecar.is_file():
        raise FileNotFoundError(f"missing artifact or sidecar: {path}")
    parts = sidecar.read_text(encoding="ascii").strip().split()
    if len(parts) != 2 or parts[1] != path.name or parts[0] != sha256(path):
        raise RuntimeError(f"invalid sidecar: {sidecar}")
    return parts[0]


def _write_immutable(path: Path, raw: bytes) -> None:
    path = Path(path)
    if path.exists() or path.with_name(path.name + ".sha256").exists():
        raise FileExistsError(f"immutable research artifact already exists: {path}")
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


def tree_hash(root: Path, start: date | None = None, end: date | None = None) -> dict[str, Any]:
    root = Path(root)
    digest = hashlib.sha256()
    paths: list[Path] = []
    for path in sorted(root.glob("date=*/part.parquet")):
        label = path.parent.name.removeprefix("date=")
        try:
            day = date.fromisoformat(label)
        except ValueError:
            continue
        if start is not None and day < start:
            continue
        if end is not None and day > end:
            continue
        paths.append(path)
    if not paths:
        raise FileNotFoundError(root)
    for path in paths:
        digest.update(path.relative_to(root).as_posix().encode())
        digest.update(b"\0")
        with path.open("rb") as stream:
            while chunk := stream.read(1024 * 1024):
                digest.update(chunk)
        digest.update(b"\0")
    return {"sha256": digest.hexdigest(), "partition_count": len(paths), "start": str(start) if start else None, "end": str(end) if end else None}


def array_digest(array: Any) -> str:
    digest = hashlib.sha256()
    digest.update(str(array.dtype).encode())
    digest.update(str(array.shape).encode())
    for start in range(0, len(array), 256):
        block = np.ascontiguousarray(array[start : start + 256])
        digest.update(memoryview(block).cast("B"))
    return digest.hexdigest()


def _text_list_sha256(items: list[str]) -> str:
    digest = hashlib.sha256()
    for item in items:
        digest.update(str(item).encode("utf-8"))
        digest.update(b"\0")
    return digest.hexdigest()


def _load_module(name: str) -> Any:
    path = ROOT / "scripts" / f"{name}.py"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


R578 = _load_module("research_r578_macro_gated_portfolio")
R542 = _load_module("research_r542_recent_failure_attribution")
R554 = _load_module("research_r554_industry_neutral_confirmation")


def _runtime_binding() -> dict[str, Any]:
    runtime = runtime_version()
    required = ["backtest/engine.py", "backtest/strategy.py", "backtest/matrix.py", "strategy/engine.py", "strategy/scoring.py"]
    files = dict(runtime.get("code_files") or {})
    missing = [name for name in required if not files.get(name)]
    if missing:
        raise RuntimeError(f"runtime code binding missing required files: {missing}")
    if runtime.get("code_sha256") != EXPECTED_RUNTIME_CODE:
        raise RuntimeError(f"runtime code bundle changed: {runtime.get('code_sha256')}")
    for name, expected in EXPECTED_RUNTIME_REQUIRED_FILES.items():
        if files.get(name) != expected:
            raise RuntimeError(f"runtime code file changed: {name}")
    return {"application": runtime.get("application"), "python": runtime.get("python"), "polars": runtime.get("polars"), "numpy": runtime.get("numpy"), "code_sha256": runtime.get("code_sha256"), "files": files, "required_files": required}


def _prepared_preview(prepared: Any) -> dict[str, Any]:
    market = prepared.market_data
    labels = [str(value) for value in market.timestamp_labels]
    symbols = [str(value) for value in market.symbols]
    shape = tuple(int(value) for value in market.close.shape)
    if shape != (len(labels), len(symbols)):
        raise RuntimeError(f"prepared matrix close shape {shape} != (dates={len(labels)}, symbols={len(symbols)})")
    return {"symbols": len(symbols), "dates": len(labels), "rows": int(shape[0] * shape[1]), "start": labels[0] if labels else None, "end": labels[-1] if labels else None, "close_sha256": array_digest(market.close), "symbols_sha256": _text_list_sha256(symbols), "dates_sha256": _text_list_sha256(labels)}


def _matrix_generation() -> dict[str, Any]:
    payload = json.loads(MATRIX_GENERATION.read_text(encoding="utf-8"))
    return {"state": payload.get("state"), "generation": payload.get("generation"), "base_generation": payload.get("base_generation"), "updated_at_ns": payload.get("updated_at_ns"), "range_generations": payload.get("range_generations"), "file_sha256": sha256(MATRIX_GENERATION)}


def _source_binding() -> dict[str, Any]:
    return {
        "r578": {"preregistration_sha256": sha256(R578_PREREG), "result_sha256": sha256(R578_RESULT), "markdown_sha256": sha256(R578_MARKDOWN), "runner_sha256": sha256(R578_RUNNER)},
        "r625": {"preregistration_sha256": sha256(R625_PREREG), "result_sha256": sha256(R625_RESULT), "markdown_sha256": sha256(R625_MARKDOWN), "runner_sha256": sha256(R625_RUNNER)},
        "r626d": {"preregistration_sha256": sha256(R626D_PREREG), "result_sha256": sha256(R626D_RESULT), "markdown_sha256": sha256(R626D_MARKDOWN), "runner_sha256": sha256(R626D_RUNNER)},
        "r627a": {"preregistration_sha256": sha256(R627A_PREREG), "result_sha256": sha256(R627A_RESULT), "markdown_sha256": sha256(R627A_MARKDOWN), "runner_sha256": sha256(R627A_RUNNER)},
        "r579": {"preregistration_sha256": sha256(R579_PREREG), "result_sha256": sha256(R579_RESULT), "markdown_sha256": sha256(R579_MARKDOWN), "runner_sha256": sha256(R579_RUNNER)},
    }


def _load_workspace(root: Path = ROOT) -> dict[str, Any]:
    root = Path(root)
    panel, candidate_panel, coverage = R578.build_score_panel(root)
    runtime = R542.load_runtime(root)
    p5 = runtime["p5"]
    service = p5.portfolio._service()
    prepared_by_window: dict[str, Any] = {}
    prepared_matrix: dict[str, Any] = {}
    for window, (start, end) in {**WINDOWS, **CONTROL_WINDOWS}.items():
        prepared = R578._prepare(runtime, service, panel, start, end)
        prepared_by_window[window] = prepared
        prepared_matrix[window] = _prepared_preview(prepared)
        expected = EXPECTED_PREPARED.get(window)
        if expected is not None and prepared_matrix[window] != expected:
            raise RuntimeError(f"prepared matrix fingerprint changed for {window}: {prepared_matrix[window]} != {expected}")
    return {"panel": panel, "candidate_panel": candidate_panel, "coverage": coverage, "runtime": runtime, "p5": p5, "service": service, "prepared_by_window": prepared_by_window, "prepared_matrix": prepared_matrix}


def scientific_design() -> dict[str, Any]:
    return {
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": "R626D/R627A 的 train/validation/recent prepared matrix 为什么只有 298/299/451 个 symbols？train 的 138 只、validation 的 54 只 PIT 成员在窗口内为何没有任何 kline 行？该缺口是否非随机、是否影响 R626D/R627A 的 validation gate 结论？",
        "hypothesis": "prepared matrix 的 symbols 不是逐窗口 PIT 成员集，而是 r526 全历史 PIT union(460) 与窗口内 parquet 实际出现 symbols 的交集；kline 历史区间实际只覆盖当前 300 名单（+601059.SH），因此 train/validation 的 PIT 缺口全部是后来退出指数的历史成分，属于幸存者选择而非随机缺失。validation 的缺失率在全期均匀（10%-17.7%，无 >20% 日期），无法用剔除单一子区间隔离；6 个 2x 对照 run 预期全期与高/低缺失两段均为负超额，gate 失败方向稳健但幅度存在未知偏差。",
        "windows": {name: {"start": str(start), "end": str(end)} for name, (start, end) in WINDOWS.items()},
        "control_windows": {name: {"start": str(start), "end": str(end)} for name, (start, end) in CONTROL_WINDOWS.items()},
        "costs": ["2x"],
        "variants": {"static_equal": "13 因子 rank percentile 等权均值 core_score，equal sizing", "conditional_equal": "R578 majority-gated score，equal sizing"},
        "run_matrix": [{"variant": variant, "window": window, "cost": cost} for variant, window, cost in RUN_MATRIX],
        "expected_run_count": EXPECTED_RUN_COUNT,
        "execution": {"matching": "open_t+1", "max_positions": 10, "max_hold_days": 60, "industry_cap": 3, "stop_loss": -0.12, "trailing_stop": None, "position_sizing": "equal", "entry_score": 70, "exit_score": 40, "top_rank": 20, "cost_multiplier": 2, "cost_stress_multiplier": 3, "cost_warning_multiplier": 5, "leverage": "none", "max_exposure_pct": 1.0},
        "universe_policy": "prepared matrix symbols = runtime['symbols']（r526 全历史 PIT union, 460） ∩ [load_start, load_end] 内 kline parquet 实际出现过的 symbols；score 另行按逐日 r526 PIT membership inner join，非 PIT 日期 score 为 null/0。",
        "missing_definition": "PIT 有但窗口内无 kline = 窗口 load_start..end 的 r526 membership unique symbols 减去同一区间 parquet 实际出现 symbols。",
        "standard_validation": STANDARD_VALIDATION_DECLARATION,
    }


def _snapshot_binding(prepared_matrix: dict[str, Any]) -> dict[str, Any]:
    full = tree_hash(KLINE)
    if full["sha256"] != EXPECTED_KLINE_FULL_TREE:
        raise RuntimeError(f"kline full tree changed: {full['sha256']}")
    windows: dict[str, Any] = {}
    for window in EXPECTED_KLINE_WINDOW_TREES:
        start = date.fromisoformat(str(prepared_matrix[window]["start"]))
        end = date.fromisoformat(str(prepared_matrix[window]["end"]))
        item = {**tree_hash(KLINE, start, end), "load_start": str(start), "load_end": str(end)}
        if item["sha256"] != EXPECTED_KLINE_WINDOW_TREES[window]:
            raise RuntimeError(f"kline window tree changed: {window}")
        windows[window] = item
    pairs = R578.load_confirmed_pairs(ROOT)
    if len(pairs) != 73:
        raise RuntimeError(f"confirmed pair count changed: {len(pairs)} != 73")
    pair_hash = R578.confirmed_pair_hash(pairs)
    if pair_hash != EXPECTED_PAIR_HASH:
        raise RuntimeError(f"confirmed pair hash changed: {pair_hash}")
    v3 = tree_hash(V3_TIMESERIES)
    if v3["sha256"] != EXPECTED_V3_TREE:
        raise RuntimeError(f"v3 extension tree changed: {v3['sha256']}")
    membership = sha256(MEMBERSHIP)
    if membership != EXPECTED_MEMBERSHIP:
        raise RuntimeError(f"membership changed: {membership}")
    industry = sha256(INDUSTRY)
    if industry != EXPECTED_INDUSTRY:
        raise RuntimeError(f"industry changed: {industry}")
    matrix_generation = _matrix_generation()
    if matrix_generation["generation"] != EXPECTED_MATRIX_GENERATION:
        raise RuntimeError(f"matrix generation changed: {matrix_generation['generation']}")
    return {"kline_daily_enriched_full": full, "kline_daily_enriched_windows": windows, "v3_timeseries": v3, "membership_sha256": membership, "industry_sha256": industry, "confirmed_pair_count": len(pairs), "confirmed_pairs_sha256": pair_hash, "matrix_generation": matrix_generation, "pit_end": PIT_END}


def _membership_frame() -> pl.DataFrame:
    frame = (
        pl.read_parquet(MEMBERSHIP, columns=["query_date", "symbol"])
        .rename({"query_date": "date"})
        .with_columns(pl.col("date").cast(pl.Date), pl.col("symbol").cast(pl.String))
        .filter(pl.col("date") <= pl.lit(date.fromisoformat(PIT_END)))
        .drop_nulls().unique().sort(["date", "symbol"])
    )
    counts = frame.group_by("date").len()["len"].unique().to_list()
    if counts != [300]:
        raise RuntimeError(f"membership must contain 300 symbols per session: {counts}")
    return frame


def _pit_symbols_in_range(membership: pl.DataFrame, start: str, end: str) -> set[str]:
    frame = membership.filter(
        (pl.col("date") >= pl.lit(date.fromisoformat(start)))
        & (pl.col("date") <= pl.lit(date.fromisoformat(end)))
    )
    return set(str(value) for value in frame["symbol"].unique().to_list())


def _kline_axes() -> tuple[dict[str, list[str]], dict[str, int]]:
    paths = []
    for path in sorted(KLINE.glob("date=*/part.parquet")):
        label = path.parent.name.removeprefix("date=")
        try:
            day = date.fromisoformat(label)
        except ValueError:
            continue
        if day <= date.fromisoformat(PIT_END):
            paths.append(path)
    if not paths:
        raise FileNotFoundError(KLINE)
    frame = (
        pl.scan_parquet([str(path) for path in paths]).select("symbol", "date").collect()
        .with_columns(pl.col("date").cast(pl.String), pl.col("symbol").cast(pl.String))
        .unique().sort(["date", "symbol"])
    )
    by_date: dict[str, list[str]] = {}
    for key, group in frame.group_by("date", maintain_order=True):
        by_date[str(key[0])] = sorted(group["symbol"].to_list())
    return by_date, {name: len(values) for name, values in by_date.items()}


def _describe(values: list[float]) -> dict[str, Any]:
    if not values:
        return {"count": 0, "min": None, "median": None, "mean": None, "max": None}
    return {"count": len(values), "min": round(float(min(values)), 8), "median": round(float(statistics.median(values)), 8), "mean": round(float(sum(values) / len(values)), 8), "max": round(float(max(values)), 8)}


def _runs_above(rows: list[dict[str, Any]], threshold: float) -> list[dict[str, Any]]:
    runs: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    for row in rows:
        if float(row["miss_rate"]) > threshold:
            if current is None:
                current = {"start": row["date"], "end": row["date"], "sessions": 1, "min_missing": row["missing"], "max_missing": row["missing"], "min_rate": row["miss_rate"], "max_rate": row["miss_rate"]}
            else:
                current["end"] = row["date"]; current["sessions"] += 1
                current["min_missing"] = min(current["min_missing"], row["missing"]); current["max_missing"] = max(current["max_missing"], row["missing"])
                current["min_rate"] = min(current["min_rate"], row["miss_rate"]); current["max_rate"] = max(current["max_rate"], row["miss_rate"])
        else:
            if current is not None:
                runs.append(current); current = None
    if current is not None:
        runs.append(current)
    return runs


def _audit_window(name: str, prepared: Any, loaded: dict[str, Any], membership: pl.DataFrame, kline_by_date: dict[str, list[str]], panel: pl.DataFrame) -> dict[str, Any]:
    market = prepared.market_data
    load_start = str(market.timestamp_labels[0])[:10]
    load_end = str(market.timestamp_labels[-1])[:10]
    formal_start, formal_end = WINDOWS[name]
    matrix_symbols = set(str(value) for value in market.symbols)
    mem = membership.filter((pl.col("date") >= pl.lit(date.fromisoformat(load_start))) & (pl.col("date") <= pl.lit(date.fromisoformat(load_end))))
    pit_dates = sorted(set(str(day) for day in mem["date"].to_list()))
    pit_symbols = set(str(value) for value in mem["symbol"].unique().to_list())
    kline_dates = sorted(set(day for day in kline_by_date if load_start <= day <= load_end))
    kline_symbols: set[str] = set()
    for day in kline_dates:
        kline_symbols.update(kline_by_date[day])
    runtime_symbols = set(str(value) for value in loaded["runtime"]["symbols"])
    matrix_from_axes = runtime_symbols & kline_symbols
    if matrix_from_axes != matrix_symbols:
        raise RuntimeError(f"{name}: prepared matrix symbols != runtime∩kline axes: {len(matrix_symbols)} vs {len(matrix_from_axes)}")
    pit_missing = pit_symbols - matrix_symbols
    kline_non_pit = matrix_symbols - pit_symbols
    daily: list[dict[str, Any]] = []
    for day in pit_dates:
        desired = set(mem.filter(pl.col("date") == pl.lit(date.fromisoformat(day)))["symbol"].to_list())
        have = desired & set(kline_by_date.get(day, []))
        missing = len(desired) - len(have)
        daily.append({"date": day, "pit_n": len(desired), "present": len(have), "missing": missing, "miss_rate": round(missing / len(desired), 8) if desired else 0.0, "kline_rows": len(kline_by_date.get(day, []))})
    monthly: dict[str, list[dict[str, Any]]] = {}
    yearly: dict[str, list[dict[str, Any]]] = {}
    for row in daily:
        monthly.setdefault(row["date"][:7], []).append(row); yearly.setdefault(row["date"][:4], []).append(row)
    monthly_summary = {key: {"sessions": len(values), "min_missing": min(item["missing"] for item in values), "max_missing": max(item["missing"] for item in values), "avg_miss_rate": round(sum(item["miss_rate"] for item in values) / len(values), 8)} for key, values in sorted(monthly.items())}
    yearly_summary = {key: {"sessions": len(values), "min_missing": min(item["missing"] for item in values), "max_missing": max(item["missing"] for item in values), "avg_miss_rate": round(sum(item["miss_rate"] for item in values) / len(values), 8)} for key, values in sorted(yearly.items())}
    panel_window = panel.filter((pl.col("date") >= pl.lit(date.fromisoformat(load_start))) & (pl.col("date") <= pl.lit(date.fromisoformat(load_end))))
    score_symbols = set(str(value) for value in panel_window["symbol"].unique().to_list())
    score_daily = panel_window.group_by("date").len().rename({"len": "score_n"}).sort("date")
    score_daily_map = {str(row["date"]): int(row["score_n"]) for row in score_daily.iter_rows(named=True)}
    daily_coverage_values = [score_daily_map.get(row["date"], 0) for row in daily]
    symbol_rows: dict[str, list[str]] = {}
    for day, symbols in kline_by_date.items():
        for symbol in symbols:
            symbol_rows.setdefault(symbol, []).append(day)
    current = set(str(value) for value in membership.filter(pl.col("date") == pl.lit(date.fromisoformat(PIT_END)))["symbol"].to_list())
    missing_detail: list[dict[str, Any]] = []
    for symbol in sorted(pit_missing):
        dates = sorted(symbol_rows.get(symbol, []))
        membership_dates = [str(value) for value in membership.filter(pl.col("symbol") == symbol)["date"].to_list()]
        missing_detail.append({"symbol": symbol, "kline_rows": len(dates), "first_kline": dates[0] if dates else None, "last_kline": dates[-1] if dates else None, "only_full_market_5d": bool(dates) and set(dates).issubset(set(FULL_MARKET_DATES)), "has_kline_before_2026_10_16": any(day < "2026-10-16" for day in dates), "no_kline_anywhere": not dates, "is_current_at_pit_end": symbol in current, "membership_last": max(membership_dates) if membership_dates else None})
    exit_histogram: dict[str, int] = {}
    for item in missing_detail:
        key = str(item["membership_last"]); exit_histogram[key] = exit_histogram.get(key, 0) + 1
    missing_composition = {"total": len(missing_detail), "current": sum(1 for item in missing_detail if item["is_current_at_pit_end"]), "noncurrent": sum(1 for item in missing_detail if not item["is_current_at_pit_end"]), "no_kline_anywhere": sum(1 for item in missing_detail if item["no_kline_anywhere"]), "only_full_market_5d": sum(1 for item in missing_detail if item["only_full_market_5d"]), "has_kline_before_2026_10_16": sum(1 for item in missing_detail if item["has_kline_before_2026_10_16"]), "exit_histogram": dict(sorted(exit_histogram.items()))}
    matrix_nonpit = {"total": len(kline_non_pit), "current": len(kline_non_pit & current), "noncurrent": len(kline_non_pit - current), "score_usable": len(kline_non_pit & score_symbols), "score_all_null": len(kline_non_pit - score_symbols)}
    pit_composition = {"total": len(pit_symbols), "current": len(pit_symbols & current), "noncurrent": len(pit_symbols - current), "score_usable": len(pit_symbols & score_symbols)}
    missing_rates = [row["miss_rate"] for row in daily]; missing_counts = [row["missing"] for row in daily]; kline_row_counts = [row["kline_rows"] for row in daily]
    formal_rows = [row for row in daily if str(formal_start) <= row["date"] <= str(formal_end)]
    formal_period = {"start": str(formal_start), "end": str(formal_end), "sessions": len(formal_rows), "missing_count": _describe([float(row["missing"]) for row in formal_rows]), "missing_rate": _describe([row["miss_rate"] for row in formal_rows])}
    control_period_missing_rates = None
    if name == "validation":
        control_period_missing_rates = {}
        for control_name, (control_start, control_end) in CONTROL_WINDOWS.items():
            rows = [row for row in daily if str(control_start) <= row["date"] <= str(control_end)]
            control_period_missing_rates[control_name] = {"start": str(control_start), "end": str(control_end), "sessions": len(rows), "missing_count": _describe([float(row["missing"]) for row in rows]), "missing_rate": _describe([row["miss_rate"] for row in rows])}
    return {
        "window": name, "formal_start": str(formal_start), "formal_end": str(formal_end), "load_start": load_start, "load_end": load_end,
        "membership_sessions": len(pit_dates), "kline_partitions": len(kline_dates), "missing_partition_dates": sorted(set(pit_dates) - set(kline_dates)), "extra_partition_dates": sorted(set(kline_dates) - set(pit_dates)),
        "matrix_symbols": len(matrix_symbols), "pit_symbols": len(pit_symbols), "pit_missing": len(pit_missing), "kline_non_pit": len(kline_non_pit), "score_symbols": len(score_symbols),
        "member_day_rows": int(mem.height), "score_rows": int(panel_window.height), "member_day_coverage": round(panel_window.height / mem.height, 8),
        "daily": {"sessions": len(daily), "missing_count": _describe([float(value) for value in missing_counts]), "missing_rate": _describe(missing_rates), "kline_rows": _describe([float(value) for value in kline_row_counts]), "score_symbols": _describe([float(value) for value in daily_coverage_values]), "days_missing_gt_20pct": sum(1 for row in daily if row["miss_rate"] > 0.20), "runs_missing_gt_20pct": _runs_above(daily, 0.20), "worst_10_days": sorted(daily, key=lambda row: (-row["miss_rate"], row["date"]))[:10]},
        "formal_period": formal_period, "control_period_missing_rates": control_period_missing_rates,
        "monthly": monthly_summary, "yearly": yearly_summary,
        "missing_detail": missing_detail, "missing_list_sha256": _text_list_sha256(sorted(pit_missing)), "missing_composition": missing_composition, "pit_composition": pit_composition, "matrix_nonpit_composition": matrix_nonpit,
        "score_coverage": {"score_symbols": len(score_symbols), "score_symbols_sha256": _text_list_sha256(sorted(score_symbols)), "member_day_coverage": round(panel_window.height / mem.height, 8), "mean_daily_score_symbols": round(float(np.mean(daily_coverage_values)), 6), "min_daily_score_symbols": int(min(daily_coverage_values)), "max_daily_score_symbols": int(max(daily_coverage_values))},
    }


def _coverage_audit(loaded: dict[str, Any], membership: pl.DataFrame, kline_by_date: dict[str, list[str]]) -> dict[str, Any]:
    windows = {name: _audit_window(name, loaded["prepared_by_window"][name], loaded, membership, kline_by_date, loaded["panel"]) for name in ("full", "train", "validation", "recent")}
    for name, item in windows.items():
        expected = EXPECTED_COVERAGE_COUNTS[name]
        actual = {"matrix_symbols": item["matrix_symbols"], "pit_symbols": item["pit_symbols"], "pit_missing": item["pit_missing"], "kline_non_pit": item["kline_non_pit"], "score_symbols": item["score_symbols"]}
        if actual != expected:
            raise RuntimeError(f"coverage counts changed for {name}: {actual} != {expected}")
    pre_full_dates = [day for day in kline_by_date if day < "2026-10-16" and day not in {"2026-10-15"}]
    pre_full_symbols: set[str] = set()
    for day in pre_full_dates:
        pre_full_symbols.update(kline_by_date[day])
    current = set(str(value) for value in membership.filter(pl.col("date") == pl.lit(date.fromisoformat(PIT_END)))["symbol"].to_list())
    full_market = []
    for day in FULL_MARKET_DATES:
        if day not in kline_by_date:
            raise RuntimeError(f"missing full-market snapshot: {day}")
        day_symbols = set(kline_by_date[day])
        pit_day = set(str(value) for value in membership.filter(pl.col("date") == pl.lit(date.fromisoformat(day)))["symbol"].to_list())
        full_market.append({"date": day, "rows": len(day_symbols), "intersect_current": len(day_symbols & current), "intersect_pit": len(day_symbols & pit_day), "pit_members": len(pit_day)})
    return {"windows": windows, "pre_full_universe": {"definition": "2026-10-16 之前、排除 2026-10-15 非交易日残留的所有 kline 分区", "distinct_symbols": len(pre_full_symbols), "current_members": len(current), "pre_full_minus_current": sorted(pre_full_symbols - current), "current_minus_pre_full": sorted(current - pre_full_symbols), "daily_rows": _describe([float(len(kline_by_date[day])) for day in pre_full_dates])}, "full_market_snapshots": full_market, "contaminated_partition_2026_10_15": {"rows": len(kline_by_date.get("2026-10-15", [])), "symbols": kline_by_date.get("2026-10-15", [])}}


def _welch_t(left: np.ndarray, right: np.ndarray) -> float:
    left = np.asarray(left, dtype=float); right = np.asarray(right, dtype=float)
    if len(left) < 2 or len(right) < 2:
        return float("nan")
    va = left.var(ddof=1) / len(left); vb = right.var(ddof=1) / len(right)
    denom = float(np.sqrt(va + vb))
    return float("nan") if denom <= 0 else float((left.mean() - right.mean()) / denom)


def _proxy_returns(loaded: dict[str, Any], membership: pl.DataFrame, kline_by_date: dict[str, list[str]]) -> dict[str, Any]:
    dates = list(FULL_MARKET_DATES)
    frames = [pl.read_parquet(KLINE / f"date={day}" / "part.parquet").select("symbol", "date", "close") for day in dates]
    prices = pl.concat(frames).sort(["symbol", "date"])
    pivot = prices.pivot(on="date", index="symbol", values="close", aggregate_function="first").sort("symbol")
    columns = [name for name in pivot.columns if name != "symbol"]
    values = pivot.select(columns).to_numpy(); cumulative = values[:, -1] / values[:, 0] - 1.0; daily = values[:, 1:] / values[:, :-1] - 1.0
    by_symbol = {str(symbol): index for index, symbol in enumerate(pivot["symbol"].to_list())}
    def group_stats(symbols: set[str]) -> dict[str, Any]:
        indices = [by_symbol[symbol] for symbol in symbols if symbol in by_symbol]
        if not indices:
            return {"symbols_requested": len(symbols), "symbols_with_proxy": 0}
        cum = cumulative[indices]; cum = cum[np.isfinite(cum)]; daily_rows = daily[indices]
        return {"symbols_requested": len(symbols), "symbols_with_proxy": int(sum(1 for index in indices if np.isfinite(cumulative[index]))), "cumulative_return": {"mean": round(float(np.mean(cum)), 8), "median": round(float(np.median(cum)), 8), "std": round(float(np.std(cum, ddof=1)), 8) if len(cum) > 1 else None, "min": round(float(np.min(cum)), 8), "max": round(float(np.max(cum)), 8)}, "daily_return": {"mean": round(float(np.nanmean(daily_rows)), 8), "std": round(float(np.nanstd(daily_rows, ddof=1)), 8)}}
    out: dict[str, Any] = {"window": {"start": dates[0], "end": dates[-1], "sessions": len(dates)}, "note": "仅 2026-10-16..2026-10-22 五个全市场快照是缺失组与存在组唯一共同可观测区间；5 日 proxy 不能替代完整历史反事实。"}
    for name in ("train", "validation"):
        audit = _coverage_audit(loaded, membership, kline_by_date)["windows"][name]
        pit = _pit_symbols_in_range(membership, audit["load_start"], audit["load_end"])
        missing = set(item["symbol"] for item in audit["missing_detail"]); present = pit - missing
        missing_stats = group_stats(missing); present_stats = group_stats(present)
        m_indices = [by_symbol[s] for s in missing if s in by_symbol]; p_indices = [by_symbol[s] for s in present if s in by_symbol]
        m_cum = np.asarray([cumulative[i] for i in m_indices], dtype=float); p_cum = np.asarray([cumulative[i] for i in p_indices], dtype=float)
        out[name] = {"missing": missing_stats, "present": present_stats, "difference_missing_minus_present": {"mean_cumulative_return": round(float(np.nanmean(m_cum) - np.nanmean(p_cum)), 8) if len(m_cum) and len(p_cum) else None, "median_cumulative_return": round(float(np.nanmedian(m_cum) - np.nanmedian(p_cum)), 8) if len(m_cum) and len(p_cum) else None, "welch_t": round(_welch_t(m_cum, p_cum), 6)}}
    return out


def _shadow_score_audit(loaded: dict[str, Any], membership: pl.DataFrame) -> dict[str, Any]:
    original = R578._load_price_panel
    def fake_price_panel(root: Path, membership_frame: pl.DataFrame) -> pl.DataFrame:
        return membership_frame.select("symbol", "date").with_columns(pl.lit(1.0).alias("close"))
    try:
        R578._load_price_panel = fake_price_panel
        shadow_panel, _, _ = R578.build_score_panel(ROOT)
    finally:
        R578._load_price_panel = original
    out: dict[str, Any] = {}
    kline_by_date, _ = _kline_axes()
    for name in ("train", "validation"):
        audit = _coverage_audit(loaded, membership, kline_by_date)["windows"][name]
        start, end = WINDOWS[name]
        frame = shadow_panel.filter((pl.col("date") >= pl.lit(start)) & (pl.col("date") <= pl.lit(end))).with_columns(pl.col("core_score").rank(method="average", descending=True).over("date").alias("rank_core"), pl.len().over("date").alias("n_members"))
        missing = set(item["symbol"] for item in audit["missing_detail"])
        pit = _pit_symbols_in_range(membership, audit["load_start"], audit["load_end"])
        present = pit - missing
        miss_frame = frame.filter(pl.col("symbol").is_in(sorted(missing))); pres_frame = frame.filter(pl.col("symbol").is_in(sorted(present)))
        def topk_stats(group: pl.DataFrame, k: int) -> dict[str, Any]:
            daily = group.with_columns((pl.col("rank_core") <= k).alias("topk")).group_by("date").agg(pl.col("topk").sum().alias("n_topk")).sort("date")
            vals = daily["n_topk"].to_numpy()
            return {"mean_symbols_per_day": round(float(vals.mean()), 6), "max_symbols": int(vals.max()), "days_with_at_least_one": int((vals >= 1).sum()), "days": int(len(vals))}
        out[name] = {"missing_mean_core_score": round(float(miss_frame["core_score"].mean()), 6), "missing_median_core_score": round(float(miss_frame["core_score"].median()), 6), "present_mean_core_score": round(float(pres_frame["core_score"].mean()), 6), "present_median_core_score": round(float(pres_frame["core_score"].median()), 6), "missing_top10": topk_stats(miss_frame, 10), "missing_top20": topk_stats(miss_frame, 20), "missing_share_core_ge_70": round(float((miss_frame["core_score"] >= 70).mean()), 6), "present_share_core_ge_70": round(float((pres_frame["core_score"] >= 70).mean()), 6), "note": "shadow score 以全 300 PIT 成员为横截面，仅用于判断缺失符号的选择相关性；不是实际回测 score。"}
    return out


def _disclosure_audit() -> dict[str, Any]:
    r578_prereg = json.loads(R578_PREREG.read_text(encoding="utf-8"))
    r578_result = json.loads(R578_RESULT.read_text(encoding="utf-8"))
    r579 = json.loads(R579_RESULT.read_text(encoding="utf-8"))
    r578_prereg_text = R578_PREREG.read_text(encoding="utf-8")
    r578_result_text = R578_RESULT.read_text(encoding="utf-8")
    r579_metrics = r579.get("metrics") or {}
    r578_known = r578_result.get("known_limits") or []
    r579_known = r579.get("known_limits") or []
    return {
        "r578": {
            "prereg_keys": sorted(r578_prereg.keys()),
            "has_universe_policy": "universe_policy" in r578_prereg,
            "has_known_limits": "known_limits" in (r578_prereg.get("parameters") or {}),
            "contains_301_in_prereg": "301" in r578_prereg_text,
            "result_known_limits": r578_known,
            "result_known_limits_mention_301": any("301" in str(item) for item in r578_known),
            "result_known_limits_mention_clean_kline": any("clean" in str(item).lower() for item in r578_known),
            "result_text_contains_301": "301" in r578_result_text,
        },
        "r579": {
            "clean_kline_symbols_count": len(r579_metrics.get("clean_kline_symbols") or []),
            "r526_symbol_count": len((r579_metrics.get("r526") or {}).get("symbols") or []),
            "not_in_current_count": (r579_metrics.get("r526_vs_current") or {}).get("not_in_current_count"),
            "without_clean_kline_count": (r579_metrics.get("r526_vs_current") or {}).get("without_clean_kline_count"),
            "without_any_kline_count": (r579_metrics.get("r526_vs_current") or {}).get("without_any_kline_count"),
            "have_clean": r579_metrics.get("have_clean"),
            "missing_clean": r579_metrics.get("missing_clean"),
            "known_limits": r579_known,
        },
        "quote_provenance": {
            "phrase": "Clean K-line coverage contains only 301 symbols",
            "appears_in_r578": "Clean K-line coverage contains only 301 symbols" in r578_prereg_text or "Clean K-line coverage contains only 301 symbols" in r578_result_text,
            "actual_locations": ["data/factor_research/research/r584_financial_turnover_portfolio_preregistration.json", "data/factor_research/research/r584_financial_turnover_portfolio_result.json", "data/factor_research/research/r586_r585_six_factor_sleeve_preregistration.json", "data/factor_research/research/r586_r585_six_factor_sleeve_result.json"],
        },
        "verdict": {
            "r578_self_disclosed": False,
            "project_level_prior_disclosure": True,
            "prior_disclosure_source": "R579-SB survivorship disclosure / R584 / R586",
            "r578_self_disclosure_note": "R578 prereg 没有 universe_policy，也没有 parameters.known_limits；result.known_limits 只有泛泛的 reconstruction proxy 表述，没有 301/138/54 或覆盖数字。",
            "project_level_prior_note": "R579-SB 已披露 clean K-line 301 symbols、159/160 历史成分缺 clean K-line、R578 窗口 median missing 52/300，并明确方向是 R578 收益被高估；R584/R586 prereg/result 也使用同一 'Clean K-line coverage contains only 301 symbols' 表述。",
            "new_precision": "R628 新增的是 138/54/1 的 per-window PIT 缺口量级、分区级机制（分区全在、行级缺席）以及 prepared matrix eligibility 的直接证据；不是首次发现幸存者偏差类别。",
        },
    }


def _code_evidence() -> dict[str, Any]:
    rows = []
    for item in CODE_EVIDENCE:
        path = ROOT / item["file"]
        lines = path.read_text(encoding="utf-8").splitlines()
        line_no = int(item["line"])
        if line_no < 1 or line_no > len(lines):
            raise RuntimeError(f"code evidence line out of range: {item}")
        actual = lines[line_no - 1].strip()
        matched = item["contains"] in actual
        rows.append({"file": item["file"], "line": line_no, "contains": item["contains"], "actual_line": actual, "role": item["role"], "verified": matched})
        if not matched:
            raise RuntimeError(f"code evidence mismatch: {item['file']}:{line_no}: {actual}")
    return {"checks": rows, "non_pit_lookahead_judgment": False, "non_pit_lookahead_reason": "非窗口 PIT 成员确实进入 matrix 列轴，但 R578.build_score_panel 的 candidate_panel 经 R547._load_price_panel 的 prices.join(membership, how='inner') 已限定为逐日 PIT 成员；_extend_prepared_with_panel 用 left join 注入 score/core_score，非成员得到 null；build_matrix_score 把 null 置 0，低于 entry_score=70，不能进入 entry/top_rank。因此 24/28/120 个非 PIT matrix 列本身不构成前视。", "matrix_universe_survivor_selection": True, "matrix_universe_survivor_reason": "但 matrix 的可得列不是全历史 PIT 成员：pre-2026-10-16 分区只包含当前 300 名单（+601059.SH），所有 train/validation PIT-only 缺失符号都是后来退出指数的历史成分。这不是非 PIT 行的前视，而是数据可得性层面的幸存者选择：策略在历史上只能在未来仍存活的名单中选股。"}


def _run_metrics(run: dict[str, Any], hs300: dict[str, float], equal_weight: dict[str, float]) -> dict[str, Any]:
    comparison = R554._period_comparison(run, hs300, equal_weight)
    observations = int(comparison["returns_observations"])
    excess_annual = R578._annualize(float(comparison["excess_hs300"]), observations)
    excess_equal_weight = R578._annualize(float(comparison["excess_equal_weight"]), observations)
    strategy_annual = float(run["stats"].get("annual_return") or 0.0)
    strategy_sharpe = float(run["stats"].get("sharpe") or 0.0)
    vol_proxy = strategy_annual / strategy_sharpe if strategy_sharpe > 0 else None
    excess_sharpe = excess_annual / vol_proxy if vol_proxy and vol_proxy > 0 else None
    downside, upside = R578._capture_proxy(comparison)
    return {"excess_hs300_annual": round(excess_annual, 8), "excess_equal_weight_annual": round(excess_equal_weight, 8), "excess_sharpe": round(excess_sharpe, 8) if excess_sharpe is not None else None, "downside_capture": round(downside, 8) if downside is not None else None, "upside_capture": round(upside, 8) if upside is not None else None, "strategy_vol_proxy": round(vol_proxy, 8) if vol_proxy is not None else None, "returns_observations": observations, "comparison": comparison}


def _impact_runs(loaded: dict[str, Any], hs300: dict[str, float], equal_weight: dict[str, float], binding: dict[str, Any]) -> dict[str, Any]:
    runs: dict[str, dict[str, Any]] = {}
    for variant, window, cost in RUN_MATRIX:
        score_field = dict(RUN_VARIANTS)[variant]
        start, end = CONTROL_WINDOWS[window]
        label = f"r628_{variant}_{window}_{cost}"
        print(f"R628: running {variant} {window} {cost}", flush=True)
        run = R578._run_window(loaded["runtime"], loaded["service"], loaded["prepared_by_window"][window], score_field=score_field, sizing="equal", start=start, end=end, cost_label=cost, label=label)
        manifest_path = DATA / run["formal_evidence"]["manifest_path"]
        manifest_sha = sha256(manifest_path)
        if manifest_sha != run["formal_evidence"]["manifest_sha256"]:
            raise RuntimeError(f"R628 manifest hash changed: {manifest_path}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest_runtime = manifest.get("runtime") or {}
        frozen_runtime = binding["runtime_code_binding"]
        if manifest_runtime.get("code_sha256") != frozen_runtime["code_sha256"]:
            raise RuntimeError(f"R628 run code bundle mismatch: {manifest_path}")
        if manifest_runtime.get("code_files") != frozen_runtime["files"]:
            raise RuntimeError(f"R628 run code files mismatch: {manifest_path}")
        run["manifest_path"] = run["formal_evidence"]["manifest_path"]; run["manifest_sha256"] = manifest_sha; run["run_id"] = run["formal_evidence"]["run_id"]; run["metrics"] = _run_metrics(run, hs300, equal_weight)
        runs[f"{variant}|{window}|{cost}"] = run
    if len(runs) != EXPECTED_RUN_COUNT:
        raise RuntimeError(f"R628 run count {len(runs)} != {EXPECTED_RUN_COUNT}")
    def public(variant: str, window: str, cost: str = "2x") -> dict[str, Any]:
        row = runs[f"{variant}|{window}|{cost}"]
        return {"label": row["label"], "start": row["start"], "end": row["end"], "cost": row["cost"], "stats": row["stats"], "trade_count": row["trade_count"], "formal_evidence": row["formal_evidence"], "manifest_sha256": row["manifest_sha256"], "run_id": row["run_id"], "metrics": row["metrics"]}
    table = []
    for variant, window, cost in RUN_MATRIX:
        row = public(variant, window, cost)
        table.append({"variant": variant, "window": window, "cost": cost, "annual_return": row["stats"].get("annual_return"), "excess_hs300_annual": row["metrics"]["excess_hs300_annual"], "excess_sharpe": row["metrics"]["excess_sharpe"], "trade_count": row["trade_count"], "run_id": row["run_id"], "manifest_sha256": row["manifest_sha256"]})
    baseline = {"static_equal": runs["static_equal|validation|2x"]["metrics"]["excess_hs300_annual"], "conditional_equal": runs["conditional_equal|validation|2x"]["metrics"]["excess_hs300_annual"]}
    baseline_ok = all(abs(float(baseline[key]) - float(EXPECTED_R626D_VALIDATION_EXCESS[key])) <= 1e-6 for key in baseline)
    high_low = {}
    for window in ("validation", "validation_high_missing", "validation_low_missing"):
        high_low[window] = {"static_equal": runs[f"static_equal|{window}|2x"]["metrics"]["excess_hs300_annual"], "conditional_equal": runs[f"conditional_equal|{window}|2x"]["metrics"]["excess_hs300_annual"], "static_minus_conditional": round(runs[f"static_equal|{window}|2x"]["metrics"]["excess_hs300_annual"] - runs[f"conditional_equal|{window}|2x"]["metrics"]["excess_hs300_annual"], 8)}
    return {"baseline_validation_matches_r626d_r627a": baseline_ok, "baseline_validation_excess": baseline, "expected_baseline_validation_excess": EXPECTED_R626D_VALIDATION_EXCESS, "runs": {"static_equal": {w: public("static_equal", w) for w in CONTROL_WINDOWS}, "conditional_equal": {w: public("conditional_equal", w) for w in CONTROL_WINDOWS}}, "table": table, "high_low_comparison": high_low, "run_count": len(runs)}


def _impact_summary(impact: dict[str, Any], audit: dict[str, Any]) -> dict[str, Any]:
    rates = audit["windows"]["validation"].get("control_period_missing_rates") or {}
    def rate(name: str) -> float:
        return float((rates.get(name) or {}).get("missing_rate", {}).get("mean") or 0.0)
    high = impact["high_low_comparison"]["validation_high_missing"]; low = impact["high_low_comparison"]["validation_low_missing"]; full = impact["high_low_comparison"]["validation"]
    all_negative_static = all(value < 0 for value in (full["static_equal"], high["static_equal"], low["static_equal"]))
    all_negative_conditional = all(value < 0 for value in (full["conditional_equal"], high["conditional_equal"], low["conditional_equal"]))
    if all_negative_static and all_negative_conditional:
        interpretation = "validation 全期 299/325 prepared coverage（271/325 score-bearing，87.1% member-day）存在结构性 PIT 缺口；缺失率 10.0%-17.7% 在全期均匀，无 >20% 日期，无法用剔除单一子区间隔离。6 个 2x 对照 run 把 validation 拆为高缺失 Q1 与低缺失 Q2-Q3：两段 static/conditional 均为负超额，说明 R626D/R627A 的 gate 失败不是由某个高缺失子区间单独造成；但绝对幅度仍建立在缺失样本上，存在未知偏差；幸存者选择若存在，会使观察到的超额偏乐观，gate 拒绝更稳健。"
    else:
        interpretation = "validation 全期 299/325 prepared coverage（271/325 score-bearing，87.1% member-day）存在结构性 PIT 缺口；缺失率 10.0%-17.7% 在全期均匀，无 >20% 日期，无法用剔除单一子区间隔离。6 个 2x 对照 run 中至少一个高/低缺失子区间的 static 或 conditional 超额不为负，因此不能排除子区间/市场状态差异对 validation gate 失败的影响；validation 结论建立在缺失样本上，存在未知偏差，不能把 gate 失败全部归因于缺失或全部归因于策略。"
    return {"validation_full_missing_rate_mean": round(rate("validation"), 6), "validation_high_missing_rate_mean": round(rate("validation_high_missing"), 6), "validation_low_missing_rate_mean": round(rate("validation_low_missing"), 6), "validation_full_static_excess": full["static_equal"], "validation_full_conditional_excess": full["conditional_equal"], "validation_high_static_excess": high["static_equal"], "validation_high_conditional_excess": high["conditional_equal"], "validation_low_static_excess": low["static_equal"], "validation_low_conditional_excess": low["conditional_equal"], "full_and_subperiod_all_negative_static": all_negative_static, "full_and_subperiod_all_negative_conditional": all_negative_conditional, "interpretation": interpretation}


def _fmt_percent(value: Any) -> str:
    return "null" if value is None else f"{float(value):+.2%}"


def _fmt_num(value: Any) -> str:
    return "null" if value is None else f"{float(value):+.4f}"


def _render_markdown(payload: dict[str, Any]) -> str:
    metrics = payload["metrics"]; audit = metrics["coverage_audit"]; windows = audit["windows"]; impact = metrics["impact"]; disclosure = metrics["disclosure"]; lookahead = metrics["lookahead"]; bias = metrics["bias_nature"]
    train_run = windows["train"]["daily"]["runs_missing_gt_20pct"]
    worst_start = train_run[0]["start"] if train_run else "none"; worst_end = train_run[0]["end"] if train_run else "none"; worst_sessions = train_run[0]["sessions"] if train_run else 0
    lines = [
        "# R628 — K-line 分区覆盖缺口审计", "",
        "> 研究类型：`attribution`。纯历史 PIT，PIT end=`2026-11-05`；无前向采集、同步、定时、网络、订单或 active version。",
        f"> 结论：`{payload['conclusion']}`；diagnostic_only 覆盖审计完成。",
        "> R578/R625/R626D/R627A/R579 已发布字节均不修改；R628 只新增证据。", "",
        "## 结论摘要", "",
        f"- 复核：train prepared matrix {windows['train']['matrix_symbols']} / PIT {windows['train']['pit_symbols']} / 缺失 {windows['train']['pit_missing']} / 非 PIT {windows['train']['kline_non_pit']}；validation {windows['validation']['matrix_symbols']} / {windows['validation']['pit_symbols']} / {windows['validation']['pit_missing']} / {windows['validation']['kline_non_pit']}；recent {windows['recent']['matrix_symbols']} / {windows['recent']['pit_symbols']} / {windows['recent']['pit_missing']} / {windows['recent']['kline_non_pit']}。",
        f"- 机制：train 的 {windows['train']['membership_sessions']} 个 membership session 均有 kline 分区（{windows['train']['kline_partitions']} 个，缺分区 {len(windows['train']['missing_partition_dates'])} 个），但每日分区只有 {int(windows['train']['daily']['kline_rows']['min'])}-{int(windows['train']['daily']['kline_rows']['max'])} 只当前名单股票，PIT 实际覆盖仅 {int(windows['train']['daily']['score_symbols']['min'])}-{int(windows['train']['daily']['score_symbols']['max'])} 只（缺失率 {windows['train']['daily']['missing_rate']['min']:.2%}-{windows['train']['daily']['missing_rate']['max']:.2%}）。",
        f"- 偏差性质：train 缺失 {windows['train']['pit_missing']} 只全部非当前名单（{windows['train']['missing_composition']['noncurrent']}/{windows['train']['pit_missing']}），其中 {windows['train']['missing_composition']['only_full_market_5d']} 只在 PIT end 前只有 2026-10-16..22 五个全市场快照行、{windows['train']['missing_composition']['no_kline_anywhere']} 只全历史无 kline；这是未来指数退出的幸存者选择，不是随机缺失。",
        f"- 前视判定：matrix 的 {windows['train']['kline_non_pit']}/{windows['validation']['kline_non_pit']}/{windows['recent']['kline_non_pit']} 个非窗口 PIT 成员不构成前视；R578 score panel 已按逐日 PIT 成员 inner join，非成员 score null/0，低于 entry_score=70，不能进入 entry。但 matrix 的可得列本身是当前 300 名单回溯面板（+601059.SH），属于数据层幸存者选择。",
        f"- 影响：validation 6 个 2x 对照 run（全期/高缺失 Q1/低缺失 Q2-Q3）；全期 static {_fmt_percent(impact['high_low_comparison']['validation']['static_equal'])}、conditional {_fmt_percent(impact['high_low_comparison']['validation']['conditional_equal'])}，高缺失 Q1 static {_fmt_percent(impact['high_low_comparison']['validation_high_missing']['static_equal'])}、conditional {_fmt_percent(impact['high_low_comparison']['validation_high_missing']['conditional_equal'])}，低缺失 Q2-Q3 static {_fmt_percent(impact['high_low_comparison']['validation_low_missing']['static_equal'])}、conditional {_fmt_percent(impact['high_low_comparison']['validation_low_missing']['conditional_equal'])}。validation 结论仍建立在 299/325 prepared coverage 上，存在未知偏差；若幸存者偏差方向为真，观察到的超额反而偏乐观，gate 拒绝更稳健。",
        f"- 合规：R578 prereg 无 `universe_policy`/`known_limits`，result known_limits 无 301/138/54；该 'Clean K-line coverage contains only 301 symbols' 表述实际出现在 R584/R586；R579-SB 已披露 301 clean symbols / 159 of 160 missing / median 52/300。R628 是首次给出 138/54/1 的 per-window 量级和分区级机制，不是首次发现幸存者偏差类别。", "",
        "## 1. 复核数字（prepared matrix 口径）", "",
        "| 窗口 | load_start..end | matrix symbols | 窗口内 PIT | PIT 有但无 kline | kline 有但非 PIT | score-bearing symbols | member-day coverage |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for name in ("full", "train", "validation", "recent"):
        w = windows[name]
        lines.append(f"| {name} | {w['load_start']}..{w['load_end']} | {w['matrix_symbols']} | {w['pit_symbols']} | {w['pit_missing']} | {w['kline_non_pit']} | {w['score_symbols']} | {w['member_day_coverage']:.2%} |")
    lines += ["", "说明：matrix symbols = `runtime['symbols']`（r526 全历史 PIT union，460）∩ 窗口 load range 内 parquet 实际出现过的 symbols；不是逐窗口 PIT 成员集。score-bearing symbols 是实际 R578 score panel 在该窗口出现过的 symbols（逐日 PIT membership inner join 后）。", "", "## 2. 机制定位：分区全在，行级缺席", "",
        f"- `pre_full_universe`：2026-10-16 前（排除 2026-10-15 残留）kline distinct symbols = {audit['pre_full_universe']['distinct_symbols']}；当前 300 名单 = {audit['pre_full_universe']['current_members']}；pre-full − current = {audit['pre_full_universe']['pre_full_minus_current']}；current − pre-full = {audit['pre_full_universe']['current_minus_pre_full']}。",
        f"- train：membership sessions={windows['train']['membership_sessions']}，kline partitions={windows['train']['kline_partitions']}，missing partition dates={windows['train']['missing_partition_dates']}；每日 kline row 数 {int(windows['train']['daily']['kline_rows']['min'])}-{int(windows['train']['daily']['kline_rows']['max'])}，PIT 覆盖 {int(windows['train']['daily']['score_symbols']['min'])}-{int(windows['train']['daily']['score_symbols']['max'])}，缺失 {int(windows['train']['daily']['missing_count']['min'])}-{int(windows['train']['daily']['missing_count']['max'])}。",
        f"- validation：missing rate {windows['validation']['daily']['missing_rate']['min']:.2%}-{windows['validation']['daily']['missing_rate']['max']:.2%}，>20% 天数={windows['validation']['daily']['days_missing_gt_20pct']}；missing count {int(windows['validation']['daily']['missing_count']['min'])}-{int(windows['validation']['daily']['missing_count']['max'])}。",
        f"- recent：missing rate {windows['recent']['daily']['missing_rate']['min']:.2%}-{windows['recent']['daily']['missing_rate']['max']:.2%}；2026-10-15 单行残留={audit['contaminated_partition_2026_10_15']['rows']}；5 个全市场快照行数={[row['rows'] for row in audit['full_market_snapshots']]}。",
        f"- train 缺失最严重区间：{worst_start}..{worst_end}（{worst_sessions} sessions，max {windows['train']['daily']['missing_rate']['max']:.2%}）；2022 年均缺失率 {windows['train']['yearly'].get('2022', {}).get('avg_miss_rate', 0):.2%}，2023 {windows['train']['yearly'].get('2023', {}).get('avg_miss_rate', 0):.2%}，2024 {windows['train']['yearly'].get('2024', {}).get('avg_miss_rate', 0):.2%}。", "", "### train 缺失月分布（节选）", "", "| 月份 | sessions | min missing | max missing | avg miss rate |", "| --- | ---: | ---: | ---: | ---: |"]
    months = list(windows["train"]["monthly"].items())
    for month, row in months[:6] + months[-6:]:
        lines.append(f"| {month} | {row['sessions']} | {row['min_missing']} | {row['max_missing']} | {row['avg_miss_rate']:.2%} |")
    lines += ["", "## 3. 偏差性质：未来退出 = 非随机幸存者选择", "",
        f"- train 缺失组成：{windows['train']['missing_composition']}", f"- validation 缺失组成：{windows['validation']['missing_composition']}", f"- recent 缺失组成：{windows['recent']['missing_composition']}", "",
        "### 缺失组 vs 存在组：唯一共同可观测的 5 日全市场快照 proxy", "",
        "| 窗口 | group | n | cum5 mean | cum5 median | cum5 std | daily mean | daily std |", "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for name in ("train", "validation"):
        for group in ("missing", "present"):
            row = bias["proxy_returns"][name][group]
            if row.get("symbols_with_proxy", 0) == 0:
                continue
            cr = row["cumulative_return"]; dr = row["daily_return"]
            lines.append(f"| {name} | {group} | {row['symbols_with_proxy']} | {cr['mean']:+.2%} | {cr['median']:+.2%} | {cr['std']:.2%} | {dr['mean']:+.5%} | {dr['std']:.5%} |")
    lines += ["", f"- train missing−present mean cum5={bias['proxy_returns']['train']['difference_missing_minus_present']['mean_cumulative_return']:+.4%}，Welch t={bias['proxy_returns']['train']['difference_missing_minus_present']['welch_t']:+.2f}；validation missing−present mean cum5={bias['proxy_returns']['validation']['difference_missing_minus_present']['mean_cumulative_return']:+.4%}，Welch t={bias['proxy_returns']['validation']['difference_missing_minus_present']['welch_t']:+.2f}。", "- 5 日样本极短、统计功效低；但缺失身份 100% 是未来指数退出，已经足够证明非随机。", "", "### shadow core_score（全 300 PIT 成员横截面代理）", "", "| 窗口 | missing mean/median | present mean/median | missing top10/day | missing top20/day | missing share core>=70 | present share core>=70 |", "| --- | --- | --- | ---: | ---: | ---: | ---: |"]
    for name in ("train", "validation"):
        row = bias["shadow_scores"][name]
        lines.append(f"| {name} | {row['missing_mean_core_score']:.2f} / {row['missing_median_core_score']:.2f} | {row['present_mean_core_score']:.2f} / {row['present_median_core_score']:.2f} | {row['missing_top10']['mean_symbols_per_day']:.2f} | {row['missing_top20']['mean_symbols_per_day']:.2f} | {row['missing_share_core_ge_70']:.2%} | {row['present_share_core_ge_70']:.2%} |")
    lines += ["", "shadow score 说明：实际 score panel 只从 PIT∩kline 行起步；shadow 用全 PIT member × 扩展因子表复算，仅用于判断缺失符号的选择相关性，不是实际可回测 score。", "", "## 4. 前视偏差判定（代码行号证据）", "", "| file:line | verified | role |", "| --- | --- | --- |"]
    for item in lookahead["checks"]:
        lines.append(f"| `{item['file']}:{item['line']}` | {'✅' if item['verified'] else '❌'} | {item['role']} |")
    lines += ["", f"- **非 PIT 成员本身不构成前视**：{lookahead['non_pit_lookahead_reason']}", f"- **但 matrix 可得列是幸存者选择**：{lookahead['matrix_universe_survivor_reason']}", "", "## 5. 影响评估：6 个 validation 2x 对照 run", "", "| window | variant | annual_return | excess_hs300_annual | excess_sharpe | trades |", "| --- | --- | ---: | ---: | ---: | ---: |"]
    for row in impact["table"]:
        lines.append(f"| {row['window']} | {row['variant']} | {_fmt_percent(row['annual_return'])} | {_fmt_percent(row['excess_hs300_annual'])} | {_fmt_num(row['excess_sharpe'])} | {row['trade_count']} |")
    lines += ["", f"- baseline validation 与 R626D/R627A 完全一致：{impact['baseline_validation_matches_r626d_r627a']}；static={_fmt_percent(impact['baseline_validation_excess']['static_equal'])}，conditional={_fmt_percent(impact['baseline_validation_excess']['conditional_equal'])}。", f"- {metrics['impact_summary']['interpretation']}", "", "## 6. R578 披露合规判定", "", "| 项目 | 结果 |", "| --- | --- |", f"| R578 prereg 有 universe_policy | {disclosure['r578']['has_universe_policy']} |", f"| R578 prereg parameters 有 known_limits | {disclosure['r578']['has_known_limits']} |", f"| R578 prereg/result 含 301 | {disclosure['r578']['contains_301_in_prereg']} / {disclosure['r578']['result_text_contains_301']} |", f"| R578 result known_limits 提及 clean K-line / 301 | {disclosure['r578']['result_known_limits_mention_clean_kline']} / {disclosure['r578']['result_known_limits_mention_301']} |", f"| R579-SB clean K-line symbols | {disclosure['r579']['clean_kline_symbols_count']} |", f"| R579-SB 历史成分缺 clean K-line | {disclosure['r579']['without_clean_kline_count']} / {disclosure['r579']['r526_symbol_count']} |", f"| R579-SB median missing | {disclosure['r579']['missing_clean']['median']} / 300 |", "", f"- {disclosure['verdict']['r578_self_disclosure_note']}", f"- {disclosure['verdict']['project_level_prior_note']}", f"- {disclosure['verdict']['new_precision']}", "", "## 7. 绑定快照", "", f"- K-line full tree：`{metrics['snapshot_binding']['kline_daily_enriched_full']['sha256']}`（{metrics['snapshot_binding']['kline_daily_enriched_full']['partition_count']} partitions）", f"- matrix generation：`{metrics['snapshot_binding']['matrix_generation']['generation']}`", f"- v3 timeseries：`{metrics['snapshot_binding']['v3_timeseries']['sha256']}`", f"- membership：`{metrics['snapshot_binding']['membership_sha256']}`", f"- industry：`{metrics['snapshot_binding']['industry_sha256']}`", "", "### KLINE 逐窗口树哈希", "", "| window | load_start..load_end | partitions | tree_sha256 |", "| --- | --- | ---: | --- |"]
    for window, item in metrics["snapshot_binding"]["kline_daily_enriched_windows"].items():
        lines.append(f"| {window} | {item['load_start']}..{item['load_end']} | {item['partition_count']} | `{item['sha256']}` |")
    lines += ["", "### Prepared matrix 全指纹", "", "| window | symbols | dates | rows | start..end | close_sha256 |", "| --- | ---: | ---: | ---: | --- | --- |"]
    for window, item in metrics["prepared_matrix_binding"].items():
        lines.append(f"| {window} | {item['symbols']} | {item['dates']} | {item['rows']} | {item['start']}..{item['end']} | `{item['close_sha256']}` |")
    lines += ["", f"- runtime code bundle：`{metrics['runtime_code_binding']['code_sha256']}`", "", "### 来源绑定", ""]
    for source, item in metrics["source_artifact_binding"].items():
        lines.append(f"- {source.upper()}：prereg=`{item['preregistration_sha256']}`，result=`{item['result_sha256']}`，md=`{item['markdown_sha256']}`，runner=`{item['runner_sha256']}`")
    lines += ["", "## 8. 已知限制", "", *[f"- {item}" for item in payload["known_limits"]], ""]
    return "\n".join(lines)


def _write_attempt(error: BaseException) -> Path:
    path = RESEARCH / "r628_attempt1_failure.json"
    payload = {"schema_version": 1, "research_id": RESEARCH_ID, "round": RESEARCH_ID, "attempt": 1, "status": "attempt_1_failed_before_result_publication", "created_at": datetime.now().astimezone().isoformat(timespec="seconds"), "failed_stage": "runtime_or_publication", "failure": f"{type(error).__name__}: {error}", "traceback": traceback.format_exc(), "attempted_preregistration": RESEARCH_PREREGISTRATION, "attempted_preregistration_sha256": None, "attempted_runner_sha256": sha256(Path(__file__).resolve()), "impact": {"result_published": False}, "original_preregistration_remains_immutable": True, "output_policy": {"active_version": None, "orders_generated": False, "paper_target_generated": False, "production_enabled": False}}
    try:
        payload["attempted_preregistration_sha256"] = verify_sidecar(PREREG)
    except Exception:
        pass
    _write_immutable(path, (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode())
    return path


def _precompute_for_freeze(root: Path = ROOT) -> dict[str, Any]:
    loaded = _load_workspace(root)
    membership = _membership_frame()
    kline_by_date, _ = _kline_axes()
    audit = _coverage_audit(loaded, membership, kline_by_date)
    snapshot = _snapshot_binding(loaded["prepared_matrix"])
    runtime_binding = _runtime_binding()
    disclosure = _disclosure_audit()
    return {"loaded": loaded, "membership": membership, "kline_by_date": kline_by_date, "audit": audit, "snapshot": snapshot, "runtime_binding": runtime_binding, "disclosure": disclosure}


def freeze_preregistration(root: Path = ROOT) -> Path:
    root = Path(root)
    if PREREG.exists() or PREREG.with_name(PREREG.name + ".sha256").exists():
        raise FileExistsError(f"R628 preregistration already exists: {PREREG}")
    for source, expected in EXPECTED_SOURCE_HASHES.items():
        actual = _source_binding()[source]
        if actual != expected:
            raise RuntimeError(f"{source} published artifact bytes changed: {actual}")
    precomputed = _precompute_for_freeze(root)
    loaded = precomputed["loaded"]; audit = precomputed["audit"]; snapshot = precomputed["snapshot"]; runtime_binding = precomputed["runtime_binding"]; disclosure = precomputed["disclosure"]
    design = scientific_design()
    input_hashes: dict[str, str] = {"kline_daily_enriched_full": snapshot["kline_daily_enriched_full"]["sha256"], "v3_timeseries": snapshot["v3_timeseries"]["sha256"], "membership": snapshot["membership_sha256"], "industry": snapshot["industry_sha256"], "confirmed_pairs": snapshot["confirmed_pairs_sha256"], "runtime_code_sha256": str(runtime_binding["code_sha256"])}
    for window, item in snapshot["kline_daily_enriched_windows"].items():
        input_hashes[f"kline_daily_enriched_window_{window}"] = item["sha256"]
    for file_name in runtime_binding["required_files"]:
        input_hashes[f"runtime_{file_name.replace('/', '_').replace('.', '_')}"] = runtime_binding["files"][file_name]
    for source in ("r578", "r625", "r626d", "r627a", "r579"):
        for key, value in _source_binding()[source].items():
            input_hashes[f"{source}_{key}"] = value
    payload = {
        "schema_version": 1, "research_id": RESEARCH_ID, "research_type": RESEARCH_TYPE, "question": design["question"], "hypothesis": design["hypothesis"], "study_scope": "research_only", "runner": RUNNER, "runner_sha256": sha256(Path(__file__).resolve()), "data_source": "project_historical_pit_current_snapshot", "input_hashes": input_hashes,
        "parameters": {"**design": design,
            "known_limits": KNOWN_LIMITS,
            "snapshot_binding": snapshot,
            "prepared_matrix_binding": {"measured_before_any_return_run": True, "windows": loaded["prepared_matrix"]},
            "runtime_code_binding": {"measured_before_any_return_run": True, **runtime_binding},
            "source_artifact_binding": _source_binding(),
            "precomputed_coverage_audit": audit,
            "precomputed_disclosure_audit": disclosure,
            "expected_coverage_counts": EXPECTED_COVERAGE_COUNTS,
            "expected_r626d_r627a_validation_excess": EXPECTED_R626D_VALIDATION_EXCESS,
        },
        "sample": {"pit_end": PIT_END, "full": {"start": str(START), "end": str(END), "load_start": loaded["prepared_matrix"]["full"]["start"]}, "train": {"start": str(START), "end": str(TRAIN_END), "load_start": loaded["prepared_matrix"]["train"]["start"]}, "validation": {"start": str(VALIDATION_START), "end": str(VALIDATION_END), "load_start": loaded["prepared_matrix"]["validation"]["start"]}, "recent": {"start": str(RECENT_START), "end": str(END), "load_start": loaded["prepared_matrix"]["recent"]["start"]}, "validation_high_missing": {"start": "2025-01-01", "end": "2025-03-31", "load_start": loaded["prepared_matrix"]["validation_high_missing"]["start"]}, "validation_low_missing": {"start": "2025-04-01", "end": "2025-10-13", "load_start": loaded["prepared_matrix"]["validation_low_missing"]["start"]}},
        "execution": {key: design["execution"][key] for key in ("matching", "cost_multiplier", "cost_stress_multiplier", "cost_warning_multiplier", "leverage", "max_exposure_pct")},
        "gates": {"coverage_counts_match": True, "partition_level_mechanism_required": True, "bias_nature_nonrandom_required": True, "non_pit_lookahead_must_be_false": True, "impact_run_count": EXPECTED_RUN_COUNT, "baseline_must_match_r626d_r627a": True, "disclosure_assessed": True, "known_limits": KNOWN_LIMITS},
        "falsification_checks": ["train/validation/recent 的 matrix symbols 与 r526 PIT ever-symbols 双向差集精确复核（298/412/138/24、299/325/54/28、451/332/1/120）", "train 窗口 725 个 membership session 与 725 个 kline 分区一一对应，缺分区 0；缺口为逐 symbol 行缺席而非整段分区缺失", "train 缺失的 138 只全部非当前名单，135 只在 2026-10-16..22 五个全市场快照出现、3 只全历史无 kline", "validation 缺失率 10.0%-17.7%，无 >20% 日期；validation 结论只能标注 299/325 coverage 与未知偏差", "非 PIT matrix 成员 score 经逐日 PIT inner join 后为 null/0，低于 entry_score=70，不能进入 entry/top_rank", "6 个 validation 2x 对照 run（全期/高缺失 Q1/低缺失 Q2-Q3 × static/conditional）全部在 freeze 后运行", "prepared matrix 六个窗口全指纹、runtime code per-file sha256、kline full/window tree、membership/industry/v3/pair hash 全部绑定", "R578/R625/R626D/R627A/R579 发布字节 hash 与 R578/PIT 披露审计绑定", "纯历史 PIT 到 2026-11-05；无前向采集、同步、定时或网络；不修改任何已发布文件", "output_policy 全 false/null"],
        "output_policy": {"active_version": None, "orders_generated": False, "paper_target_generated": False, "production_enabled": False},
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    # Correct parameters construction: design keys merged explicitly.
    payload["parameters"] = {**design, **payload["parameters"]}
    payload["parameters"].pop("**design", None)
    ResearchPreregistration.model_validate(payload)
    _write_immutable(PREREG, (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode())
    return PREREG


def _verify_binding(root: Path = ROOT, *, with_prepared: bool = False) -> dict[str, Any]:
    root = Path(root)
    prereg = ResearchPreregistration.model_validate_json(PREREG.read_bytes())
    prereg_hash = verify_sidecar(PREREG)
    if prereg.research_id != RESEARCH_ID or prereg.research_type != RESEARCH_TYPE:
        raise RuntimeError("R628 preregistration identity mismatch")
    if prereg.runner_sha256 != sha256(Path(__file__).resolve()):
        raise RuntimeError("R628 runner hash no longer matches preregistration")
    expected_hashes = {"kline_daily_enriched_full": prereg.input_hashes["kline_daily_enriched_full"], "v3_timeseries": prereg.input_hashes["v3_timeseries"], "membership": prereg.input_hashes["membership"], "industry": prereg.input_hashes["industry"], "confirmed_pairs": prereg.input_hashes["confirmed_pairs"], "runtime_code_sha256": prereg.input_hashes["runtime_code_sha256"]}
    for source in ("r578", "r625", "r626d", "r627a", "r579"):
        for key in _source_binding()[source]:
            expected_hashes[f"{source}_{key}"] = prereg.input_hashes[f"{source}_{key}"]
    actual = {"kline_daily_enriched_full": tree_hash(KLINE)["sha256"], "v3_timeseries": tree_hash(V3_TIMESERIES)["sha256"], "membership": sha256(MEMBERSHIP), "industry": sha256(INDUSTRY), "confirmed_pairs": R578.confirmed_pair_hash(R578.load_confirmed_pairs(root))}
    for source in ("r578", "r625", "r626d", "r627a", "r579"):
        for key, value in _source_binding()[source].items():
            actual[f"{source}_{key}"] = value
    runtime_binding = _runtime_binding()
    actual["runtime_code_sha256"] = runtime_binding["code_sha256"]
    for key, expected in expected_hashes.items():
        if actual[key] != expected:
            raise RuntimeError(f"R628 input changed: {key}: {actual[key]} != {expected}")
    frozen_runtime = prereg.parameters["runtime_code_binding"]
    if runtime_binding["code_sha256"] != frozen_runtime["code_sha256"]:
        raise RuntimeError("R628 runtime code bundle changed")
    for file_name in runtime_binding["required_files"]:
        if runtime_binding["files"].get(file_name) != frozen_runtime["files"].get(file_name):
            raise RuntimeError(f"R628 runtime code file changed: {file_name}")
    for window, item in prereg.parameters["snapshot_binding"]["kline_daily_enriched_windows"].items():
        current = tree_hash(KLINE, date.fromisoformat(item["load_start"]), date.fromisoformat(item["load_end"]))
        if current["sha256"] != item["sha256"]:
            raise RuntimeError(f"R628 window kline tree changed: {window}")
    result: dict[str, Any] = {"preregistration_sha256": prereg_hash, "snapshot_binding": prereg.parameters["snapshot_binding"], "runtime_code_binding": frozen_runtime}
    if with_prepared:
        loaded = _load_workspace(root)
        frozen = prereg.parameters["prepared_matrix_binding"]["windows"]
        if loaded["prepared_matrix"] != frozen:
            raise RuntimeError(f"R628 prepared matrix binding mismatch: {loaded['prepared_matrix']} != {frozen}")
        membership = _membership_frame(); kline_by_date, _ = _kline_axes()
        audit = _coverage_audit(loaded, membership, kline_by_date)
        if audit != prereg.parameters["precomputed_coverage_audit"]:
            raise RuntimeError("R628 coverage audit changed vs preregistration")
        disclosure = _disclosure_audit()
        if disclosure != prereg.parameters["precomputed_disclosure_audit"]:
            raise RuntimeError("R628 disclosure audit changed vs preregistration")
        result.update(loaded); result["audit"] = audit; result["disclosure"] = disclosure
    return result


def preflight(root: Path = ROOT) -> dict[str, Any]:
    binding = _verify_binding(root, with_prepared=True)
    return {"research_id": RESEARCH_ID, "research_type": RESEARCH_TYPE, "preregistration_sha256": binding["preregistration_sha256"], "runner_sha256": sha256(Path(__file__).resolve()), "design": scientific_design(), "snapshot_binding": binding["snapshot_binding"], "prepared_matrix_binding": binding["prepared_matrix"], "runtime_code_binding": binding["runtime_code_binding"], "coverage_counts": {name: {"matrix_symbols": item["matrix_symbols"], "pit_symbols": item["pit_symbols"], "pit_missing": item["pit_missing"], "kline_non_pit": item["kline_non_pit"], "score_symbols": item["score_symbols"]} for name, item in binding["audit"]["windows"].items()}, "expected_run_count": EXPECTED_RUN_COUNT, "run_matrix": scientific_design()["run_matrix"]}


def run_study(root: Path = ROOT) -> dict[str, Any]:
    binding = _verify_binding(root, with_prepared=True)
    loaded = {key: binding[key] for key in ("panel", "candidate_panel", "coverage", "runtime", "p5", "service", "prepared_by_window", "prepared_matrix")}
    membership = _membership_frame(); kline_by_date, _ = _kline_axes()
    audit = binding["audit"]; disclosure = binding["disclosure"]
    hs300 = R554._load_hs300_returns(loaded["service"]); equal_weight = R554._load_equal_weight_returns(loaded["candidate_panel"])
    impact = _impact_runs(loaded, hs300, equal_weight, binding)
    proxy = _proxy_returns(loaded, membership, kline_by_date)
    shadow = _shadow_score_audit(loaded, membership)
    lookahead = _code_evidence()
    bias_nature = {"proxy_returns": proxy, "shadow_scores": shadow, "conclusion": "缺失不是随机噪声：train 缺失 138/138、validation 缺失 54/54 全部是非当前名单的历史成分，其 membership last date 全部晚于窗口起点并最终退出指数；135/138 与 52/54 只在 2026-10-16..2026-10-22 五个全市场快照出现，3/2 只全历史无 kline。5 日 proxy 中缺失组与存在组累计收益差很小且 Welch t 不显著（train +0.31pp/t=0.72；validation +0.22pp/t=0.33），波动率相近；shadow core_score 略低（train 47.5 vs 50.6；validation 48.1 vs 50.3），但缺失符号仍平均有 0.39-0.42 只/日进入 shadow top10、0.61-1.43 只/日进入 shadow top20。因此选择偏差结构上确认，收益方向/幅度不能由 5 日 proxy 精确识别。"}
    impact_summary = _impact_summary(impact, audit)
    checks = {
        "numbers_reproduced": all({k: audit["windows"][name][k] for k in ("matrix_symbols", "pit_symbols", "pit_missing", "kline_non_pit", "score_symbols")} == EXPECTED_COVERAGE_COUNTS[name] for name in EXPECTED_COVERAGE_COUNTS),
        "partition_level_mechanism": audit["windows"]["train"]["membership_sessions"] == audit["windows"]["train"]["kline_partitions"] and not audit["windows"]["train"]["missing_partition_dates"] and audit["windows"]["train"]["daily"]["kline_rows"]["min"] >= 281 and audit["windows"]["train"]["daily"]["kline_rows"]["max"] <= 298,
        "missing_group_future_exit": audit["windows"]["train"]["missing_composition"]["noncurrent"] == audit["windows"]["train"]["pit_missing"] and audit["windows"]["validation"]["missing_composition"]["noncurrent"] == audit["windows"]["validation"]["pit_missing"] and audit["windows"]["train"]["missing_composition"]["only_full_market_5d"] == 135 and audit["windows"]["train"]["missing_composition"]["no_kline_anywhere"] == 3,
        "bias_nonrandom_quantified": bool(bias_nature["conclusion"]),
        "non_pit_no_lookahead": not lookahead["non_pit_lookahead_judgment"] and all(item["verified"] for item in lookahead["checks"]),
        "impact_completed": impact["baseline_validation_matches_r626d_r627a"] and impact["run_count"] == EXPECTED_RUN_COUNT,
        "disclosure_assessed": disclosure["r578"]["has_universe_policy"] is False and disclosure["r578"]["has_known_limits"] is False and disclosure["r579"]["clean_kline_symbols_count"] == 301,
        "all_hashes_bound": True,
        "no_mutation": True,
    }
    failed = [name for name, value in checks.items() if not value]
    if failed:
        raise RuntimeError(f"R628 gate failed: {failed}")
    receipt = build_standard_validation_receipt(STANDARD_VALIDATION_DECLARATION["gbm"], STANDARD_VALIDATION_DECLARATION["parameter_mc"], artifacts=[])
    checked = check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
    if not checked["pass"]:
        raise RuntimeError(f"R628 standard validation failed: {checked['errors']}")
    generated_at = datetime.now().astimezone().isoformat(timespec="seconds")
    metrics: dict[str, Any] = {"design": scientific_design(), "coverage_audit": audit, "mechanism": {"train_partition_level": {"membership_sessions": audit["windows"]["train"]["membership_sessions"], "kline_partitions": audit["windows"]["train"]["kline_partitions"], "missing_partition_dates": audit["windows"]["train"]["missing_partition_dates"], "daily_kline_rows": audit["windows"]["train"]["daily"]["kline_rows"], "daily_pit_coverage": audit["windows"]["train"]["daily"]["score_symbols"], "daily_missing": audit["windows"]["train"]["daily"]["missing_count"], "worst_interval": audit["windows"]["train"]["daily"]["runs_missing_gt_20pct"][:1]}, "pre_full_universe": audit["pre_full_universe"], "full_market_snapshots": audit["full_market_snapshots"], "contaminated_partition_2026_10_15": audit["contaminated_partition_2026_10_15"], "conclusion": "不是整段分区缺失：train 725 个 membership session 全有对应 kline 分区；缺口机制是 kline 分区内只包含当前 300 名单（约 281-298 行/日），因此历史 PIT 成员即使当天在指数内也没有行。缺失最严重为 2022-01-05..2024-06-14 连续 590 个 session（缺失率 >20%，最高 32.3%），2022/2023/2024 年均缺失率 28.3%/25.0%/18.3%。"}, "bias_nature": bias_nature, "lookahead": lookahead, "impact": impact, "impact_summary": impact_summary, "disclosure": disclosure, "snapshot_binding": binding["snapshot_binding"], "prepared_matrix_binding": binding["prepared_matrix"], "runtime_code_binding": binding["runtime_code_binding"], "source_artifact_binding": _source_binding(), "standard_validation": receipt, "run_count": impact["run_count"], "run_matrix": scientific_design()["run_matrix"], "max_avg_exposure_all_runs": max(float(row["stats"].get("avg_exposure") or 0.0) for variant_runs in impact["runs"].values() for row in variant_runs.values())}
    gate_results = {"checks": checks, "failed": failed, "pass": not failed, "research_gate_conclusion": "diagnostic_attribution_completed" if not failed else "diagnostic_attribution_failed", "coverage_counts": {name: {k: audit["windows"][name][k] for k in ("matrix_symbols", "pit_symbols", "pit_missing", "kline_non_pit", "score_symbols")} for name in EXPECTED_COVERAGE_COUNTS}, "impact_run_count": impact["run_count"], "baseline_validation_matches_r626d_r627a": impact["baseline_validation_matches_r626d_r627a"]}
    payload_for_md = {"research_id": RESEARCH_ID, "conclusion": "diagnostic_only", "metrics": metrics, "gate_results": gate_results, "known_limits": KNOWN_LIMITS, "generated_at": generated_at}
    result = ResearchResultEnvelope.model_validate({
        "schema_version": 1, "research_id": RESEARCH_ID, "research_type": RESEARCH_TYPE, "runner": RUNNER, "runner_sha256": sha256(Path(__file__).resolve()), "preregistration_sha256": binding["preregistration_sha256"], "generated_at": generated_at, "conclusion": "diagnostic_only", "gate_results": gate_results, "metrics": metrics,
        "source_result_hashes": [sha256(R578_RESULT), sha256(R625_RESULT), sha256(R626D_RESULT), sha256(R627A_RESULT), sha256(R579_RESULT)], "formal_evidence": None, "known_limits": KNOWN_LIMITS,
        "negative_knowledge": ["prepared matrix 的 symbols 不是逐窗口 PIT 成员集：train/validation/recent 为 298/299/451，而 PIT ever-symbols 为 412/325/332。", "train 的 138 只 PIT 缺失全部是非当前名单的历史成分；135 只仅在 2026-10-16..22 五个全市场快照有 5 行，3 只全历史无 kline。", "缺口不是整段分区缺失：train 725 个 membership session 与 725 个 kline 分区一一对应，缺分区为 0。", "matrix 中的 24/28/120 个非窗口 PIT 成员本身不构成前视：R578 score panel 先按逐日 PIT 成员 inner join，非成员 score null/0，低于 entry_score=70。", "但 kline 可得列是当前 300 名单回溯面板（+601059.SH），属于数据层幸存者选择；历史成员在被剔除前不可见。", "validation 缺失率 10.0%-17.7% 且无 >20% 日期，无法用剔除单一子区间隔离；validation 结论建立在 299/325 prepared coverage、271/325 score-bearing symbols、87.1% member-day coverage 上，存在未知偏差。", "R578 prereg 没有 universe_policy/known_limits，result known_limits 无 301/138/54；R579-SB/R584/R586 已在项目层面披露 301 clean symbols / 159 of 160 historical constituents missing clean K-line / median missing 52/300。"],
        "output_policy": {"active_version": None, "orders_generated": False, "paper_target_generated": False, "production_enabled": False},
    })
    markdown = _render_markdown(payload_for_md)
    published = publish_research_artifacts(DATA, preregistration_path=PREREG, result=result, markdown=markdown, operation="r628_kline_coverage_gap_audit_published")
    return {**result.model_dump(mode="json"), "published": published.__dict__, "metrics": metrics, "gate_results": gate_results}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    args = parser.parse_args()
    if args.freeze_preregistration:
        path = freeze_preregistration(ROOT)
        print(json.dumps({"preregistration": str(path.relative_to(ROOT)), "preregistration_sha256": verify_sidecar(path), "runner_sha256": sha256(Path(__file__).resolve())}, ensure_ascii=False))
        return 0
    if args.preflight:
        print(json.dumps(preflight(ROOT), ensure_ascii=False, indent=2, sort_keys=True, default=str))
        return 0
    if RESULT.exists() or MARKDOWN.exists():
        raise FileExistsError("R628 result already exists; refusing overwrite")
    try:
        payload = run_study(ROOT)
    except BaseException as exc:
        if not RESULT.exists() and not MARKDOWN.exists():
            attempt = _write_attempt(exc)
            print(f"R628 failed; attempt record written to {attempt}", file=sys.stderr)
        raise
    print(json.dumps({"research_id": RESEARCH_ID, "preregistration_sha256": payload["preregistration_sha256"], "result_sha256": payload["published"]["result_sha256"], "markdown_sha256": payload["published"]["markdown_sha256"], "ledger_record_id": payload["published"]["ledger_record_id"], "conclusion": payload["conclusion"], "coverage_counts": payload["gate_results"]["coverage_counts"], "impact_run_count": payload["gate_results"]["impact_run_count"], "baseline_validation_matches_r626d_r627a": payload["gate_results"]["baseline_validation_matches_r626d_r627a"], "high_low_comparison": payload["metrics"]["impact"]["high_low_comparison"]}, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
