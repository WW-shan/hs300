"""月度差分字段「后向性」契约（RED，以 xfail(strict=True) 表达）。

背景（2026-12-04 R580-LA / R580-LA2 审计实测）
------------------------------------------------
`scripts/build_alt_factor_data.py` 的 money_supply 段落中：

    .with_columns(
        (pl.col("m1_m2_scissors") - pl.col("m1_m2_scissors").shift(1))
        .alias("m1_m2_scissors_chg_1m")
    )
    .sort("effective_date")        # ← sort 在 shift 之后

而 `data/research/macro/money_supply.parquet` 是**降序**（首行 2026年10月份）。
因此 `shift(1)` 取到的是**时间上更晚**的一行，存储值 ≡ `-(下月 - 本月)`，
即「前向差分取负号」，含有未来一个月的信息 → 前视缺陷。

实测（distinct-daily 口径，主代理独立复核）：
    resolved_rows=2150, eq_backward=98 (0.04558140),
    not_eq_backward=2052 (0.95441860), eq_-forward=2150 (1.0)
铁证：ext_data date=2026-10-16 存储 -1.3000000000000007，
      正确后向差分 -0.5999999999999996，(未来-当前)=+1.3000000000000007。

本文件的角色
------------
- 「缺陷存在」类断言 → xfail(strict=True)：当前红，修复 builder / 重建 ext_data 后
  会 XPASS 并因 strict 失败，强制移除标记，缺口不会被静默遗忘。
- 「已验证安全」类断言（level / shibor / etf / 三版本一致性）→ 不加标记，必须真绿，
  防止修复时误伤。

约定同 `backend/tests/test_kline_partition_quarantine.py`。
"""

from __future__ import annotations

import importlib.util
import sys
from datetime import date
from pathlib import Path

import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
FIELD = "m1_m2_scissors_chg_1m"
EXT_VERSIONS = (
    "alt_hs300",
    "alt_hs300_v2_2026_11_30",
    "alt_hs300_v3_2026_12_02",
)
PROBE_DATE = date(2026, 10, 16)
TOL = 1e-9

DEFECT_REASON = (
    "m1_m2_scissors_chg_1m 前视缺陷尚未修复：build_alt_factor_data.py 的 "
    ".shift(1) 早于 .sort(\"effective_date\")，源 money_supply.parquet 为降序，"
    "存储值是『下月 - 本月』取负号（前向差分），不是 trailing 后向差分。"
    "修复 builder 并重建 ext_data v4 后本测试会 XPASS，请移除本标记。"
)


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _load_builder(module_name: str = "bafd_under_test"):
    """按文件路径加载 builder 模块（scripts 不是 package，且不应触发 main()）。"""
    path = ROOT / "scripts" / "build_alt_factor_data.py"
    spec = importlib.util.spec_from_file_location(module_name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _money_supply_monthly() -> pl.DataFrame:
    """从原始降序 parquet 还原月度剪刀差序列（升序）。"""
    ms = pl.read_parquet(DATA / "research" / "macro" / "money_supply.parquet")
    return (
        ms.select(
            [
                pl.concat_str(
                    [
                        pl.col("月份")
                        .cast(pl.String)
                        .str.replace("年", "-")
                        .str.replace("月份", ""),
                        pl.lit("-01"),
                    ]
                )
                .str.strptime(pl.Date, "%Y-%m-%d", strict=False)
                .alias("month_date"),
                pl.col("货币(M1)-同比增长").cast(pl.Float64, strict=False).alias("_m1"),
                pl.col("货币和准货币(M2)-同比增长")
                .cast(pl.Float64, strict=False)
                .alias("m2_yoy"),
            ]
        )
        .filter(pl.col("month_date").is_not_null())
        .with_columns([(pl.col("_m1") - pl.col("m2_yoy")).alias("scissors")])
        .sort("month_date")
    )


def _expected_series(column: str = "scissors", *, diff: bool = True) -> pl.DataFrame:
    """正确口径：升序后取 trailing 1 期差分（或原 level），并按 +45 天 / 60 天新鲜度上屏。"""
    value = (
        pl.col(column) - pl.col(column).shift(1) if diff else pl.col(column)
    ).alias("_expected")
    monthly = _money_supply_monthly().with_columns(
        [
            (pl.col("month_date") + pl.duration(days=45)).alias("effective_date"),
            value,
        ]
    )
    return monthly.select(["effective_date", "_expected"])


def _asof_expected(
    dates: pl.DataFrame, column: str = "scissors", *, diff: bool = True
) -> pl.DataFrame:
    joined = dates.sort("date").join_asof(
        _expected_series(column, diff=diff),
        left_on="date",
        right_on="effective_date",
        strategy="backward",
        check_sortedness=False,
    )
    age = (pl.col("date") - pl.col("effective_date")).dt.total_days()
    return joined.with_columns(
        pl.when(age <= 60).then(pl.col("_expected")).otherwise(None).alias("_expected")
    ).select(["date", "_expected"])


def _ext_daily(version: str, column: str = FIELD) -> pl.DataFrame:
    parts = sorted((DATA / "ext_data" / version / "timeseries").glob("date=*/part.parquet"))
    assert parts, f"缺少 ext 分区: {version}"
    return (
        pl.scan_parquet(parts, hive_partitioning=True)
        .select(["date", column])
        .collect()
        .unique(subset=["date"])
        .sort("date")
    )


def _negated_forward_series() -> pl.DataFrame:
    """『下月 - 本月』取负号，即当前缺陷实际存储的语义。"""
    monthly = _money_supply_monthly()
    # 源是降序 → 在原顺序上 shift(1) 等价于取「下一行 = 更晚一个月」
    raw = pl.read_parquet(DATA / "research" / "macro" / "money_supply.parquet")
    order = (
        raw.select(
            [
                pl.concat_str(
                    [
                        pl.col("月份")
                        .cast(pl.String)
                        .str.replace("年", "-")
                        .str.replace("月份", ""),
                        pl.lit("-01"),
                    ]
                )
                .str.strptime(pl.Date, "%Y-%m-%d", strict=False)
                .alias("month_date"),
                pl.col("货币(M1)-同比增长").cast(pl.Float64, strict=False).alias("_m1"),
                pl.col("货币和准货币(M2)-同比增长")
                .cast(pl.Float64, strict=False)
                .alias("m2_yoy"),
            ]
        )
        .filter(pl.col("month_date").is_not_null())
        .with_columns(
            [
                (pl.col("_m1") - pl.col("m2_yoy")).alias("scissors"),
                (pl.col("month_date") + pl.duration(days=45)).alias("effective_date"),
            ]
        )
        # 保留 parquet 原始（降序）顺序，不 sort。
        # 降序下 shift(1) 取到更晚一个月 => _neg_fwd = 当前月 - 下月（前向取负号）。
        # _prev/_next 用于识别「非判别行」：当上月值 == 下月值时，
        # 后向差分与「前向取负号」必然相等（巧合），该行不具备判别力。
        .with_columns([
            (pl.col("scissors") - pl.col("scissors").shift(1)).alias("_neg_fwd"),
            pl.col("scissors").shift(-1).alias("_prev"),
            pl.col("scissors").shift(1).alias("_next"),
        ])
        .sort("effective_date")
    )
    assert monthly.height == order.height
    return order.select(["effective_date", "_neg_fwd", "_prev", "_next"])


def _asof_neg_forward(dates: pl.DataFrame) -> pl.DataFrame:
    joined = dates.sort("date").join_asof(
        _negated_forward_series(),
        left_on="date",
        right_on="effective_date",
        strategy="backward",
        check_sortedness=False,
    )
    age = (pl.col("date") - pl.col("effective_date")).dt.total_days()
    return joined.with_columns(
        pl.when(age <= 60).then(pl.col("_neg_fwd")).otherwise(None).alias("_neg_fwd")
    ).select(["date", "_neg_fwd", "_prev", "_next"])


# ---------------------------------------------------------------------------
# A. 缺陷存在（RED）
# ---------------------------------------------------------------------------


def test_stored_field_equals_trailing_backward_difference():
    """主断言：存储值必须等于 trailing 后向差分（当前月 - 上月）。"""
    daily = _ext_daily("alt_hs300_v4_2026_12_04")
    expected = _asof_expected(daily.select("date"))
    joined = daily.join(expected, on="date").filter(pl.col(FIELD).is_not_null())
    matched = joined.filter((pl.col(FIELD) - pl.col("_expected")).abs() < TOL).height
    assert matched == joined.height, (
        f"{FIELD} 只有 {matched}/{joined.height} 行等于 trailing 后向差分。"
        "根因：scripts/build_alt_factor_data.py 中 .shift(1) 早于 "
        '.sort("effective_date")，而 money_supply.parquet 为降序。'
    )
    assert joined.height > 0, "无可用非空样本，测试前提不成立"


def test_stored_field_is_not_negated_forward_difference():
    """反前视断言：存储值不得等于『下月 - 本月』取负号（当前 2150/2150 都等于它）。"""
    daily = _ext_daily("alt_hs300_v4_2026_12_04")
    neg = _asof_neg_forward(daily.select("date"))
    joined = daily.join(neg, on="date").filter(pl.col(FIELD).is_not_null())
    # 只保留判别行：上月值 != 下月值。若上月 == 下月，后向差分与「前向取负号」
    # 必然相等（数学恒等），这类行无法区分修复与否，必须排除，否则强断言不成立。
    joined = joined.filter((pl.col("_prev") - pl.col("_next")).abs() > TOL)
    assert joined.height > 0, "无判别行，测试前提不成立"
    equal = joined.filter((pl.col(FIELD) - pl.col("_neg_fwd")).abs() < TOL).height
    assert equal == 0, (
        f"{FIELD} 有 {equal}/{joined.height} 行等于『下月 - 本月』取负号，"
        "说明字段携带了未来一个月的信息（前视）。"
    )


@pytest.mark.parametrize(
    "relative",
    [
        "scripts/build_alt_factor_data.py",
        "scripts/_r265_build_alt_factor_data_r131.py",
    ],
)
def test_money_supply_block_sorts_before_shift(relative: str):
    """静态校验：同一 money_supply 段落内，排序必须发生在 shift 之前。"""
    source = (ROOT / relative).read_text(encoding="utf-8")
    start = source.index('money_path = macro_dir / "money_supply.parquet"')
    end = source.index("out = out.join_asof(", start)
    block = source[start:end]
    shift_at = block.index(".shift(1)")
    sort_at = block.index('.sort("effective_date")')
    assert sort_at < shift_at, (
        f"{relative}: .sort(\"effective_date\") 出现在 .shift(1) 之后"
        f"（shift@+{shift_at}, sort@+{sort_at}），降序源会取到未来月份。"
    )


def test_builder_live_function_returns_trailing_difference():
    """调用真实 builder 函数 `_macro_extra_daily`，验证它在探针日返回后向差分。"""
    builder = _load_builder("bafd_live_probe")
    probe_dates = [date(2026, 9, 15), date(2026, 10, 16)]
    frame = builder._macro_extra_daily(probe_dates)
    row = frame.filter(pl.col("date") == PROBE_DATE)
    assert row.height == 1, "探针日缺失"
    stored = row[FIELD].to_list()[0]
    assert stored is not None and abs(stored - (-0.6)) < TOL, (
        f"{PROBE_DATE} 的 {FIELD} = {stored}，期望 -0.6（trailing 后向差分）。"
        "实测存储值为 -1.3，即『下月 - 本月』取负号。"
    )


def test_builder_descending_synthetic_input_yields_backward_difference(tmp_path):
    """降序合成输入鲁棒性：真实 builder 函数对降序 parquet 也必须产出后向差分。

    合成月份（降序写入 parquet）→ 剪刀差(m1-m2)：
        2026-12 → 5.0, 2026-11 → 15.0, 2026-10 → 5.0, 2026-09 → 13.0, 2026-08 → 5.0
    正确 trailing 后向差分（升序后）：
        2026-09-15 → None, 2026-10-16 → +8.0, 2026-11-15 → -8.0, 2026-12-16 → +10.0
    缺陷（降序上 shift）：
        2026-09-15 → -8.0, 2026-10-16 → +8.0, 2026-11-15 → -10.0, 2026-12-16 → +10.0
    → 探针 2026-09-15 与 2026-11-15 可区分两种实现。
    """
    macro_dir = tmp_path / "research" / "macro"
    macro_dir.mkdir(parents=True)
    synthetic = pl.DataFrame(
        {
            "月份": [
                "2026年12月份",
                "2026年11月份",
                "2026年10月份",
                "2026年09月份",
                "2026年08月份",
            ],
            "货币(M1)-同比增长": [10.0, 20.0, 10.0, 18.0, 10.0],
            "货币和准货币(M2)-同比增长": [5.0, 5.0, 5.0, 5.0, 5.0],
        }
    )
    synthetic.write_parquet(macro_dir / "money_supply.parquet")

    builder = _load_builder("bafd_synthetic_probe")
    original_data = builder.DATA
    builder.DATA = tmp_path
    try:
        frame = builder._macro_extra_daily(
            [date(2026, 9, 15), date(2026, 11, 15)]
        )
    finally:
        builder.DATA = original_data

    sep = frame.filter(pl.col("date") == date(2026, 9, 15))[FIELD].to_list()[0]
    nov = frame.filter(pl.col("date") == date(2026, 11, 15))[FIELD].to_list()[0]
    assert sep is None, f"2026-09-15 应为 None（首个可观测月），实际 {sep}"
    assert nov is not None and abs(nov - (-8.0)) < TOL, (
        f"2026-11-15 应为 -8.0（5.0-13.0），实际 {nov}。"
        "若为 -10.0，说明 shift 在 sort 之前取到了 2026-11 的未来值。"
    )


# ---------------------------------------------------------------------------
# B. 已验证安全（必须真绿，防止修复时误伤）
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("level_field", ["m1_m2_scissors", "m2_yoy"])
def test_level_fields_remain_asof_backward(level_field: str):
    """level 字段必须保持 asof-backward 对齐（实测 2163/2163）。"""
    daily = _ext_daily("alt_hs300_v3_2026_12_02", level_field)
    source_col = "scissors" if level_field == "m1_m2_scissors" else "m2_yoy"
    joined = daily.join(
        _asof_expected(daily.select("date"), source_col, diff=False), on="date"
    )
    valid = joined.filter(pl.col(level_field).is_not_null())
    assert valid.height > 0
    matched = valid.filter((pl.col(level_field) - pl.col("_expected")).abs() < TOL).height
    assert matched == valid.height, f"{level_field} 仅 {matched}/{valid.height} 对齐"


def test_shibor_3m_chg_20d_remains_backward():
    """shibor_3m_chg_20d 必须保持 trailing shift(20)（实测 2163/2163）。"""
    shibor = pl.read_parquet(DATA / "research" / "macro" / "shibor.parquet")
    ref = (
        shibor.select(
            [
                pl.col("日期").cast(pl.Date, strict=False).alias("date"),
                pl.col("3M-定价").cast(pl.Float64, strict=False).alias("v"),
            ]
        )
        .filter(pl.col("date").is_not_null() & pl.col("v").is_not_null())
        .unique(subset=["date"], keep="last")
        .sort("date")
        .with_columns((pl.col("v") - pl.col("v").shift(20)).alias("_expected"))
        .select(["date", "_expected"])
    )
    daily = _ext_daily("alt_hs300_v3_2026_12_02", "shibor_3m_chg_20d")
    joined = daily.join(ref, on="date").filter(
        pl.col("shibor_3m_chg_20d").is_not_null()
    )
    assert joined.height > 0
    matched = joined.filter(
        (pl.col("shibor_3m_chg_20d") - pl.col("_expected")).abs() < TOL
    ).height
    assert matched == joined.height, (
        f"shibor_3m_chg_20d 仅 {matched}/{joined.height} 等于 trailing shift(20)"
    )


def test_etf_share_chg_1m_remains_backward():
    """etf_share_chg_1m 必须保持「快照月度环比 + 1 天上屏」（T5 报 1412/1412）。"""
    paths = sorted((DATA / "research" / "r74_etf_flow").glob("*.parquet"))
    if not paths:
        pytest.skip("data/research/r74_etf_flow 不存在，无法复核该字段")
    raw = pl.concat([pl.read_parquet(p) for p in paths], how="diagonal_relaxed")
    shares = (
        raw.filter(pl.col("基金代码").cast(pl.String) == "510300")
        .select(
            [
                pl.col("统计日期").cast(pl.Date, strict=False).alias("snapshot_date"),
                pl.col("基金份额").cast(pl.Float64, strict=False).alias("_shares"),
            ]
        )
        .filter(pl.col("snapshot_date").is_not_null() & (pl.col("_shares") > 0))
        .unique(subset=["snapshot_date"], keep="last")
        .sort("snapshot_date")
        .with_columns(
            [
                (pl.col("_shares") / pl.col("_shares").shift(1) - 1.0).alias("_expected"),
                (pl.col("snapshot_date") + pl.duration(days=1)).alias("effective_date"),
            ]
        )
        .select(["effective_date", "_expected"])
    )
    daily = _ext_daily("alt_hs300_v3_2026_12_02", "etf_share_chg_1m")
    joined = (
        daily.sort("date")
        .join_asof(
            shares,
            left_on="date",
            right_on="effective_date",
            strategy="backward",
            check_sortedness=False,
        )
        .filter(pl.col("etf_share_chg_1m").is_not_null())
    )
    assert joined.height > 0
    matched = joined.filter(
        (pl.col("etf_share_chg_1m") - pl.col("_expected")).abs() < TOL
    ).height
    assert matched == joined.height, (
        f"etf_share_chg_1m 仅 {matched}/{joined.height} 等于月度环比"
    )


def test_ext_versions_agree_on_common_non_null_dates():
    """v1/v2/v3 在该字段的共同非空日期上必须完全同值（实测 2129/2129）。

    注意：v2 的尾部提前为 null（last_non_null=2026-10-15，v1/v3=2026-11-13），
    因此只在三者共同非空的日期上比较。
    """
    frames = {v: _ext_daily(v) for v in EXT_VERSIONS}
    joined = frames[EXT_VERSIONS[0]]
    for v in EXT_VERSIONS[1:]:
        joined = joined.join(frames[v], on="date", suffix=f"_{v}")
    others = [c for c in joined.columns if c != "date" and c != FIELD]
    common = joined.filter(pl.col(FIELD).is_not_null())
    for c in others:
        common = common.filter(pl.col(c).is_not_null())
    assert common.height > 0, "三版本没有共同非空日期，测试前提不成立"
    for c in others:
        bad = common.filter((pl.col(FIELD) - pl.col(c)).abs() >= TOL).height
        assert bad == 0, f"{FIELD} 与 {c} 有 {bad}/{common.height} 行不一致"
