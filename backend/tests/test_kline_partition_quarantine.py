"""K 线污染分区隔离契约。

本文件是 `docs/superpowers/specs/2026-12-04-kline-partition-quarantine-design.md`
§3 隔离 API 的可执行契约。实现位于
`backend/app/data_quality/kline_partitions.py`。

状态语义（2026-12-04）：
    - 隔离模块已实现，原先 9 个 `xfail(strict=True)` 实例（8 个装饰器）已移除，
      现在必须**真实通过**。
    - 地面真值用例（已登记异常分区真实存在、两表分区集合相同）始终真绿，
      证明隔离机制的前提成立。

设计要点（见设计文档）：
- `2026-10-15` 是**非交易日残留**（kline_index_daily 无该分区；r526 当日 0 成员）。
- `2026-10-16/19/20/21/22` 是**全市场快照**（5563–5570 行），正常分区约 228–301 行。
- 已登记异常分区在 `kline_daily` 与 `kline_daily_enriched` 中**完全一致**
  （行数、symbol 集合），包括截止日后新增四日。
- 隔离机制**只过滤读取**，**不得**改写磁盘分区字节。
- 需要全市场快照的下游必须显式 `allow_quarantined=True`。
"""
from __future__ import annotations

import hashlib
import json
import os
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
DATA = Path(os.environ.get("DATA_DIR", ROOT / "data"))

NON_TRADING_DAY = date(2026, 10, 15)
FULL_MARKET_SNAPSHOTS = (
    date(2026, 10, 16),
    date(2026, 10, 19),
    date(2026, 10, 20),
    date(2026, 10, 21),
    date(2026, 10, 22),
)
POST_CUTOFF_UNIVERSE_DATES = (
    date(2026, 12, 2),
    date(2026, 12, 3),
    date(2026, 12, 4),
    date(2026, 12, 7),
)
EXPECTED_ROWS = {
    date(2026, 10, 15): 1,
    date(2026, 10, 16): 5570,
    date(2026, 10, 19): 5563,
    date(2026, 10, 20): 5567,
    date(2026, 10, 21): 5566,
    date(2026, 10, 22): 5567,
    date(2026, 12, 2): 5574,
    date(2026, 12, 3): 5575,
    date(2026, 12, 4): 5577,
    date(2026, 12, 7): 450,
}
NORMAL_ROW_BOUNDS = (200, 400)


def _require_module():
    """导入隔离模块；缺失时给出明确的失败信息。"""

    try:
        from app.data_quality import kline_partitions
    except Exception as exc:  # noqa: BLE001  # pragma: no cover - 仅在模块缺失/损坏时触发
        pytest.fail(
            "kline_partition_quarantine 模块导入失败。\n"
            "实现应位于 backend/app/data_quality/kline_partitions.py，"
            "契约见 docs/superpowers/specs/2026-12-04-kline-partition-quarantine-design.md §3：\n"
            "  backend/app/data_quality/kline_partitions.py\n"
            "  - QUARANTINED / NON_TRADING_DAY_PARTITIONS / FULL_MARKET_SNAPSHOT_PARTITIONS\n"
            "  - quarantined_dates(table) / quarantine_filter(table)\n"
            "  - scan_kline_safe(table, data_dir, allow_quarantined=False)\n"
            "  - partition_rows(partition_dir) / invariant_violations(data_dir, table)\n"
            f"当前导入错误：{type(exc).__name__}: {exc}"
        )
    return kline_partitions


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _audit_data_path(relative_path: str) -> Path:
    path = Path(relative_path)
    assert path.parts and path.parts[0] == "data"
    return DATA.joinpath(*path.parts[1:])


def _partition_path(table: str, day: date) -> Path:
    return DATA / table / f"date={day.isoformat()}" / "part.parquet"


def _write_portable_partition_tree(tmp_path: Path, table: str) -> Path:
    import polars as pl

    data_dir = tmp_path / "data"
    for day, rows in EXPECTED_ROWS.items():
        path = data_dir / table / f"date={day.isoformat()}" / "part.parquet"
        path.parent.mkdir(parents=True)
        pl.DataFrame({
            "date": [day] * rows,
            "symbol": [f"S{index:05d}" for index in range(rows)],
        }).write_parquet(path)
    normal_day = date(2026, 9, 1)
    path = data_dir / table / f"date={normal_day.isoformat()}" / "part.parquet"
    path.parent.mkdir(parents=True)
    pl.DataFrame({
        "date": [normal_day] * 250,
        "symbol": [f"N{index:05d}" for index in range(250)],
    }).write_parquet(path)
    return data_dir


# ---------------------------------------------------------------------------
# 0. 模块存在性
# ---------------------------------------------------------------------------


def test_quarantine_module_is_implemented():
    """隔离模块必须存在，且导出设计文档约定的公开符号。"""
    module = _require_module()
    for name in (
        "QUARANTINED",
        "NON_TRADING_DAY_PARTITIONS",
        "FULL_MARKET_SNAPSHOT_PARTITIONS",
        "NORMAL_ROW_BOUNDS",
        "quarantined_dates",
        "quarantine_filter",
        "scan_kline_safe",
        "partition_rows",
        "invariant_violations",
    ):
        assert hasattr(module, name), f"缺少公开符号: {name}"


# ---------------------------------------------------------------------------
# 1. 先证明「污染真实存在」——这是隔离机制的前提，不依赖待实现模块
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("table", ["kline_daily", "kline_daily_enriched"])
def test_polluted_partitions_really_exist_on_disk(table: str):
    """全部登记异常分区的行数必须与实测一致（两表相同）。"""
    import polars as pl

    for day, expected in EXPECTED_ROWS.items():
        path = _partition_path(table, day)
        assert path.is_file(), f"缺少分区文件: {path}"
        rows = pl.read_parquet(path, columns=["symbol"]).height
        assert rows == expected, f"{table} {day} 行数 {rows} != 期望 {expected}"


def test_daily_and_enriched_partition_sets_are_identical():
    """两表的日期分区集合必须完全相同（设计文档 §1.1）。"""
    daily = {p.name for p in (DATA / "kline_daily").glob("date=*")}
    enriched = {p.name for p in (DATA / "kline_daily_enriched").glob("date=*")}
    assert daily == enriched


# ---------------------------------------------------------------------------
# 2. 安全扫描契约
# ---------------------------------------------------------------------------


def test_safe_scan_excludes_non_trading_day(tmp_path: Path):
    """默认安全扫描不得返回 2026-10-15（非交易日残留）。"""
    module = _require_module()
    data_dir = _write_portable_partition_tree(tmp_path, "kline_daily_enriched")
    frame = module.scan_kline_safe("kline_daily_enriched", data_dir).select("date").collect()
    assert frame.height > 0, "安全扫描不应返回空表"
    assert NON_TRADING_DAY not in set(frame["date"].to_list()), (
        "2026-10-15 是非交易日残留，默认安全扫描必须排除它"
    )


def test_safe_scan_excludes_full_market_snapshots(tmp_path: Path):
    """默认安全扫描不得返回 5 个全市场快照日。"""
    module = _require_module()
    data_dir = _write_portable_partition_tree(tmp_path, "kline_daily_enriched")
    frame = module.scan_kline_safe("kline_daily_enriched", data_dir).select("date").collect()
    present = set(frame["date"].to_list())
    leaked = sorted(day for day in FULL_MARKET_SNAPSHOTS if day in present)
    assert not leaked, f"默认安全扫描泄漏了全市场快照日: {leaked}"


def test_safe_scan_excludes_post_cutoff_universe_snapshots(tmp_path: Path):
    """固定历史研究截止日之后的新宇宙快照不得回流到默认安全扫描。"""
    module = _require_module()
    data_dir = _write_portable_partition_tree(tmp_path, "kline_daily_enriched")
    frame = module.scan_kline_safe("kline_daily_enriched", data_dir).select("date").collect()
    present = set(frame["date"].to_list())
    leaked = sorted(day for day in POST_CUTOFF_UNIVERSE_DATES if day in present)
    assert not leaked, f"默认安全扫描泄漏了截止日后异常分区: {leaked}"


def test_safe_scan_row_invariant(tmp_path: Path):
    """安全扫描的每个日期行数必须落在正常区间（实测 228–301，留 200–400 余量）。"""
    import polars as pl

    module = _require_module()
    data_dir = _write_portable_partition_tree(tmp_path, "kline_daily_enriched")
    bounds = tuple(getattr(module, "NORMAL_ROW_BOUNDS", NORMAL_ROW_BOUNDS))
    stats = (
        module.scan_kline_safe("kline_daily_enriched", data_dir)
        .group_by("date")
        .agg(pl.len().alias("rows"))
        .collect()
    )
    low, high = bounds
    bad = stats.filter((pl.col("rows") < low) | (pl.col("rows") > high)).sort("date")
    assert bad.height == 0, f"安全扫描仍返回越界分区:\n{bad}"


def test_daily_and_enriched_share_quarantine():
    """两表必须共用同一份隔离日期清单（实测两表异常分区完全一致）。"""
    module = _require_module()
    daily = set(module.quarantined_dates("kline_daily"))
    enriched = set(module.quarantined_dates("kline_daily_enriched"))
    assert daily == enriched
    assert daily == {
        NON_TRADING_DAY,
        *FULL_MARKET_SNAPSHOTS,
        *POST_CUTOFF_UNIVERSE_DATES,
    }


def test_post_cutoff_quarantine_has_audit_sidecar():
    """新增隔离日期必须绑定可复核的只读审计及 sidecar。"""
    import polars as pl

    module = _require_module()
    audit = ROOT / "docs" / "research-audits" / "2026-12-10-post-cutoff-kline-partition-anomalies.json"
    sidecar = audit.with_suffix(".json.sha256")
    assert audit.is_file()
    assert sidecar.is_file()
    expected = _sha256(audit)
    recorded = sidecar.read_text(encoding="utf-8").split()[0]
    assert recorded == expected
    dates = {entry.date for entry in module.POST_CUTOFF_UNIVERSE_PARTITIONS}
    assert dates == set(POST_CUTOFF_UNIVERSE_DATES)

    payload = json.loads(audit.read_text(encoding="utf-8"))
    assert payload["research_cutoff"] == "2026-11-05"
    cutoff = date.fromisoformat(payload["research_cutoff"])
    unions: dict[str, set[str]] = {}
    for source_name, source in payload["membership_sources"].items():
        if source_name == "hash_algorithm" or source_name == "cutoff_filter":
            continue
        source_path = _audit_data_path(source["path"])
        assert _sha256(source_path) == source["sha256"]
        membership = pl.read_parquet(
            source_path, columns=["query_date", "symbol"]
        ).filter(pl.col("query_date") <= cutoff)
        symbols = set(membership["symbol"].unique().to_list())
        unions[source_name] = symbols
        assert len(symbols) == source["union_symbol_count"]
        bundle = hashlib.sha256("|".join(sorted(symbols)).encode()).hexdigest()
        assert bundle == source["union_symbols_sha256"]

    current_payload = pl.read_json(DATA / "hs300" / "current_members.json").row(
        0, named=True
    )
    current_symbols = {item["symbol"] for item in current_payload["members"]}
    audit_date = date.fromisoformat(payload["generated_at"][:10])
    current_as_of = date.fromisoformat(current_payload["as_of"])
    comparison_symbols = current_symbols
    if current_as_of > audit_date:
        reference = DATA / "factor_research" / "research" / (
            "r630_fixed_current_universe_evaluation_result.json"
        )
        reference_sidecar = reference.with_suffix(reference.suffix + ".sha256")
        assert reference.is_file()
        assert reference_sidecar.is_file()
        reference_digest = _sha256(reference)
        assert reference_sidecar.read_text(encoding="utf-8").split()[0] == reference_digest
        reference_payload = json.loads(reference.read_text(encoding="utf-8"))
        assert reference_payload["research_id"] == "R630"
        fixed_members = reference_payload["metrics"]["snapshot_binding"]["current_members"]
        assert date.fromisoformat(fixed_members["as_of"]) <= audit_date
        assert fixed_members["count"] == 300
        comparison_symbols = {
            item["symbol"]
            for item in reference_payload["metrics"]["universe"]["coverage_table"]
        }
        assert len(comparison_symbols) == fixed_members["count"]
    for row in payload["anomalies"]:
        day = date.fromisoformat(row["date"])
        symbol_sets: dict[str, set[str]] = {}
        for table, table_row in row["tables"].items():
            path = _audit_data_path(table_row["path"])
            assert _sha256(path) == table_row["sha256"]
            symbols = set(pl.read_parquet(path, columns=["symbol"])["symbol"].to_list())
            symbol_sets[table] = symbols
            assert len(symbols) == table_row["distinct_symbols"]
            assert len(symbols) == table_row["rows"] == EXPECTED_ROWS[day]
            assert len(symbols & comparison_symbols) == table_row["overlap_current_members"]
            assert (
                len(symbols & unions["r526_unified_pit_bundle_window"])
                == table_row["overlap_r526_union_to_cutoff"]
            )
            assert (
                len(symbols & unions["r78_daily_membership"])
                == table_row["overlap_r78_union_to_cutoff"]
            )
        assert symbol_sets["kline_daily"] == symbol_sets["kline_daily_enriched"]
        assert row["table_symbol_sets_equal"] is True


def test_invariant_violations_is_empty():
    """除已登记隔离分区外，全库不得存在其他行数越界分区。"""
    module = _require_module()
    violations = module.invariant_violations(DATA, "kline_daily_enriched")
    assert violations == [], f"发现未登记的越界分区: {violations}"


# ---------------------------------------------------------------------------
# 3. opt-in 必须能取回全市场快照（证明「隔离」不是「删除」）
# ---------------------------------------------------------------------------


def test_opt_in_returns_full_market_snapshot(tmp_path: Path):
    """allow_quarantined=True 时必须能显式取回 5570 行的全市场快照。"""
    import polars as pl

    module = _require_module()
    data_dir = _write_portable_partition_tree(tmp_path, "kline_daily_enriched")
    frame = (
        module.scan_kline_safe("kline_daily_enriched", data_dir, allow_quarantined=True)
        .filter(pl.col("date") == date(2026, 10, 16))
        .select("date")
        .collect()
    )
    assert frame.height == EXPECTED_ROWS[date(2026, 10, 16)]


# ---------------------------------------------------------------------------
# 4. 只读红线：隔离机制不得改写磁盘
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("table", ["kline_daily", "kline_daily_enriched"])
def test_quarantine_does_not_touch_disk(table: str, tmp_path: Path):
    """调用安全扫描前后，全部登记异常分区文件的 sha256 必须完全不变。"""
    module = _require_module()
    data_dir = _write_portable_partition_tree(tmp_path, table)
    before = {
        day: _sha256(data_dir / table / f"date={day.isoformat()}" / "part.parquet")
        for day in EXPECTED_ROWS
    }

    module.scan_kline_safe(table, data_dir).select("date").collect()

    after = {
        day: _sha256(data_dir / table / f"date={day.isoformat()}" / "part.parquet")
        for day in EXPECTED_ROWS
    }
    assert before == after, "隔离机制改写了磁盘分区字节（违反只读红线）"
