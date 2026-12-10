# K 线污染分区显式隔离机制 —— 只读诊断与设计草案

> 状态：**设计草案，尚未实现**。本文只做只读诊断，不修改任何 `backend/app/**` 实现代码，
> 不修改任何 K 线分区字节，不修改任何已发布研究结果。
>
> 作者：T2 子代理（2026-12-04）。所有数字由 `backend/.venv/bin/python` + polars 独立重算。

## 2026-12-10 补充：截止日后宇宙异常

固定历史研究截止日为 `2026-11-05`。2026-12-10 只读复核发现截止日后另有四个真实交易日分区不满足 HS300 正常宇宙口径：

| date | rows（两表一致） | 分类 | 处置 |
| --- | ---: | --- | --- |
| 2026-12-02 | 5574 | full-market snapshot | 默认读取排除 |
| 2026-12-03 | 5575 | full-market snapshot | 默认读取排除 |
| 2026-12-04 | 5577 | full-market snapshot | 默认读取排除 |
| 2026-12-07 | 450 | extended membership snapshot | 默认读取排除 |

这四日仍满足“只过滤读取、不改写磁盘”的硬红线；`allow_quarantined=True` 可显式取回。回测引擎与 regime 聚合路径原本就使用 `non_trading_day_filter()`；该谓词现同时排除截止日后异常宇宙，因此无需改动历史 runtime bundle 文件即可避免这些分区进入默认历史面板。`post_cutoff_universe_filter()` 保留为显式组合入口。证据见 `docs/research-audits/2026-12-10-post-cutoff-kline-partition-anomalies.json`。

---

## 0. 结论摘要（先给结论）

1. **6 个异常分区在 `kline_daily` 与 `kline_daily_enriched` 中完全一致**：分区集合相同（各 2163 个），
   6 个分区的行数与 distinct symbol 逐项相同。除这 6 个外，其余 **2157 个分区全部落在 228–301 行**。
2. **`2026-10-15` 是非交易日残留**（`kline_index_daily` 无该分区；r526 名单当日 0 个成员）：
   单行 `002294.SZ`，`quote_ts=null`。
3. **`2026-10-16/19/20/21/22` 是全市场快照**（5563–5570 行），不是「坏数据」，而是
   **宇宙口径不一致**：正常分区约 300 只（当前 HS300 名单），这 5 天却是全市场。
   对「按日横截面聚合」的消费者，`total_count` 会从 300 跳到 5570（**18.6 倍**）；
   对需要 PIT 历史成员的消费者，这 5 天反而是**唯一**包含历史成分的完整横截面。
   → 因此隔离语义必须是「**宇宙口径不一致、需显式 opt-in**」，**不是**「删除坏数据」。
4. **现有 `app.services.data_integrity.inspect_daily_partition()` 对这 6 个分区全部返回 `None`** ——
   它检测的是「盘中快照残留（quote_ts 早于收盘）」，不检测「横截面规模异常」。
   → 仓库确实**没有**宇宙规模级别的隔离机制。
5. **后端默认 loader 会吃到这 6 个分区**：`scan_enriched_parquet(parquet_glob(data/kline_daily_enriched))`
   原样返回 1 / 5570 / 5563 / 5567 / 5566 / 5567 行。
6. **已发布的 R578 / R579 结果不受影响**（主代理已实测，本文复核了机制）：
   `research_r547_incremental_factor_screen.py:241 _load_price_panel()` 先按 460 个 r526 symbol
   `is_in` 过滤，再与名单做 `(symbol,date)` inner join，把 5570 行压回 299–300 行；
   `2026-10-15` 因名单当日 0 成员而自动消失。
   → 本任务的目标是「**给未来的 loader 加可测试的隔离契约**」，**不是**「修复历史结果」。

---

## 1. 独立重算：6 个异常分区

### 1.1 逐项实测（两表对比）

| date | `kline_daily` rows | `kline_daily_enriched` rows | distinct symbol | 两表一致 | 性质 |
| --- | ---: | ---: | ---: | :---: | --- |
| 2026-10-15 | 1 | 1 | 1 | ✅ | 非交易日残留 |
| 2026-10-16 | 5570 | 5570 | 5570 | ✅ | 全市场快照 |
| 2026-10-19 | 5563 | 5563 | 5563 | ✅ | 全市场快照 |
| 2026-10-20 | 5567 | 5567 | 5567 | ✅ | 全市场快照 |
| 2026-10-21 | 5566 | 5566 | 5566 | ✅ | 全市场快照 |
| 2026-10-22 | 5567 | 5567 | 5567 | ✅ | 全市场快照 |

- `kline_daily` 分区数 = **2163**；`kline_daily_enriched` 分区数 = **2163**；
- 分区集合**完全相同**（`set(a) == set(b)`，双向差集均为空）。
- `distinct symbol == rows`（每个 symbol 每天恰好一行，无重复）。

### 1.2 全库分布（证明「恰好只有这 6 个异常」）

| 表 | 分区数 | min | median | max | 228–301 行分区数 | 异常分区数 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `kline_daily` | 2163 | 1 | 286 | 5570 | **2157** | 6 |
| `kline_daily_enriched` | 2163 | 1 | 286 | 5570 | **2157** | 6 |

- 正常区间最小：`2018-01-23` … `2018-01-29`，各 **228** 行。
- 正常区间最大：`2026-09-07` … `2026-09-11`，各 **301** 行。
- 用 `<200 或 >400` 作判据，异常集合**恰好**是上面 6 个，无其他离群值。

### 1.3 两表语义关系（不是简单的复制）

- `daily.high / low / close` 与 `enriched.raw_high / raw_low / raw_close`
  **逐行完全相等**（实测 `2026-10-16`、`2026-10-19`、`2026-10-22`、`2026-09-11`，diff = 0）。
- `enriched.open / high / low / close` 是**复权后**价格；`daily` 是**原始**价格。
  实测 `2026-10-16` 有 39 行价格不同，这 39 个 symbol **全部**在 `data/adj_factor/all.parquet` 中，
  即价差完全由复权解释（非数据损坏）。
- 列数：`kline_daily` = 8 列（`2026-10-16` 为 9 列，含 `quote_ts`）；
  `kline_daily_enriched` = 15 列。
- → 两张表在「宇宙口径」上**必须同步隔离**；在「价格语义」上不可混用
  （需要原始价用 `raw_*` 或 `kline_daily`，需要复权价用 `kline_daily_enriched`）。

### 1.3b 全市场快照的「宇宙膨胀倍数」（决定性量化）

对 5 个快照日，分别计算「分区内 symbol 集合」与「当前 300 名单」「r526 当日 300 成员」的交集：

| date | 分区行数 | ∩ 当前 300 名单 | ∩ r526 当日 PIT 成员 | 宇宙膨胀 |
| --- | ---: | ---: | ---: | ---: |
| 2026-10-16 | 5570 | **300** | **299**（缺 `601059.SH`，其干净 K 线止于 2026-09-14） | **18.6×** |
| 2026-10-19 | 5563 | **300** | **300** | **18.5×** |
| 2026-10-20 | 5567 | **300** | **300** | **18.6×** |
| 2026-10-21 | 5566 | **300** | **300** | **18.6×** |
| 2026-10-22 | 5567 | **300** | **300** | **18.6×** |

**这是本设计最重要的语义结论**：
这 5 个分区**不是坏数据**——它们完整包含当日应有的 300 只（或 299 只），
只是同时多带了约 5270 只非 HS300 股票。因此：
- 对「个股价格序列」消费者：这 5 天是**可用且更完整**的（能补上历史成分）。
- 对「按日横截面聚合」消费者：分母被放大 18.6 倍，宽度/家数/均值全部失真。
- **正确处置是「显式 opt-in」而不是「删除」**。

---

### 1.4 `2026-10-15` 为什么是非交易日残留

- `data/kline_index_daily` 的 2154 个分区中**没有** `date=2026-10-15`
  （前后为 `2026-10-14`、`2026-10-16`）。
- r526 名单（`r526_unified_pit_bundle_window/daily_snapshots.parquet`）当日 **0 个成员**。
- 该分区唯一一行：`002294.SZ`，`close=raw_close=30.58`，`volume=186767`，
  `amount=5.7649e8`，`quote_ts=null`。
- `app.services.data_integrity.inspect_daily_partition(..., "kline_daily", 2026-10-15, deep=True)`
  → **`None`**（因为 `quote_ts=null` 被判为「权威历史行」）。
- → 这是一条**跨源证据（指数日历 + 名单）才能识别**的伪交易日行，现有单表完整性检查看不见。

### 1.5 现有完整性机制的能力边界（实测）

| 调用 | 结果 |
| --- | --- |
| `inspect_daily_partition(2026-10-15, "kline_daily")` | `None` |
| `inspect_daily_partition(2026-10-16, "kline_daily")` | `None` |
| `inspect_daily_partition(2026-10-19/20/21/22, "kline_daily")` | `None` |
| `inspect_daily_partition(2026-09-11, "kline_daily")`（干净对照） | `None` |
| `inspect_daily_partition(..., "kline_daily_enriched")` | `ValueError: 不支持的日K资产类型` |

- `data_integrity._partition_snapshot_defects()` 的语义是「盘中实时行残留」，
  判据是 `quote_ts` 落在当日 `[00:00, 15:00)`；
- 6 个异常分区的行 `quote_ts` 全为 `null`（权威历史），因此**不会被现有机制标记**。
- → 需要**新增**一个正交的「宇宙规模 / 交易日合法性」维度。

---

## 2. 影响面：完整读取入口清单

> 扫描方式：`grep -rn 'kline_daily' / 'kline_daily_enriched' --include='*.py' backend/app scripts`，
> 再逐个阅读调用点，判断是否有 symbol 过滤 / 名单 join / 是否只取日期。
> 分类含义：
> - **裸扫（污染）**：无 symbol 过滤、无名单 join，直接对整目录做统计或返回。
> - **安全**：有 symbol 过滤或名单 inner join。
> - **仅日期**：只用分区目录名推导交易日/日期集合 → 会被 `2026-10-15` 污染。
> - **写入路径**：enriched 生成/修复，不消费横截面统计。

### 2.1 通用 helper（无策略，全部调用方继承）

| 文件:行 | 符号 | 行为 | 判定 |
| --- | --- | --- | --- |
| `backend/app/parquet.py:44` | `parquet_glob()` | 生成 glob，无过滤 | 无策略 |
| `backend/app/parquet.py:71` | `scan_parquet_compat()` | `pl.scan_parquet` 包装 | 无策略 |
| `backend/app/parquet.py:77` | `scan_daily_parquet()` | 同上 + schema | 无策略 |
| `backend/app/parquet.py:83` | `scan_enriched_parquet()` | 同上 + schema | 无策略 |

### 2.2 DuckDB 视图（影响所有 SQL 消费者）

| 文件:行 | 符号 | 行为 | 判定 |
| --- | --- | --- | --- |
| `backend/app/tickflow/repository.py:203-222` | `_register_views()` | 把 `kline_daily`、`kline_daily_enriched`→`kline_enriched` 挂成裸 glob 视图 | **裸扫（污染）** |
| `backend/app/tickflow/repository.py:234-262` | `_register_unified_views()` | 由上面视图 UNION 出 `kline_*_all` | 继承污染 |
| `backend/app/tickflow/repository.py:2836-2837` | 视图重建字典 | `kline_daily` / `kline_enriched` 裸 glob | **裸扫（污染）** |
| `backend/app/tickflow/repository.py:2380` | `SELECT min(date) FROM kline_daily` | 只取最小日期 | 不受影响 |
| `backend/app/tickflow/repository.py:2430` | `_scan_date_partition_dirs(kline_daily)` | **枚举分区目录名** | **仅日期（污染）** |
| `backend/app/tickflow/repository.py:2445` | `SELECT max(date) FROM kline_daily` | 只取最大日期 | 不受影响 |

### 2.3 Repository 区间读取

| 文件:行 | 符号 | 行为 | 判定 |
| --- | --- | --- | --- |
| `backend/app/tickflow/repository.py:2146` | `_scan_daily_symbol()` | `symbol ==` 过滤 | **安全** |
| `backend/app/tickflow/repository.py:2174` | `_scan_daily_batch()` | `symbol.is_in(symbols)` | **安全** |
| `backend/app/tickflow/repository.py:653-690` | `refresh_enriched_cache()` | `scan_enriched_parquet(_enriched_glob)` + 仅日期过滤，收集**全部 symbol** 的历史窗口 | **裸扫（污染）** |

### 2.4 回测引擎

| 文件:行 | 符号 | 行为 | 判定 |
| --- | --- | --- | --- |
| `backend/app/backtest/engine.py:685-712` | `load_panel()` | `scan_enriched_parquet(enriched_glob)`；仅当 `symbols is not None` 才过滤；`symbols=None`（全宇宙回测）时裸扫 | **条件污染**（`symbols=None` 时污染） |
| `backend/app/backtest/engine.py:356` | `load_panel_for_backtest()` | 包装 `load_panel` | 继承 |

### 2.5 指标管道（写入路径）

| 文件:行 | 符号 | 行为 | 判定 |
| --- | --- | --- | --- |
| `backend/app/indicators/pipeline.py:1640-1649` | enriched 增量生成 | 以 `kline_daily` 目录为源；`new_dates_only` 跳过 enriched 已存在的日期 → 6 个异常日期已存在，正常运行时**不会重算** | **写入路径**（不污染研究读数） |
| `backend/app/indicators/pipeline.py:1684` | 新日期批次读取 | 只读「daily 有、enriched 无」的日期 | **写入路径** |
| `backend/app/indicators/pipeline.py:1774` | 全量 / 除权重算 | 全量模式会**重新生成**这 6 个分区（幂等但会保留异常宇宙） | **写入路径**（需在实现阶段单独决策） |
| `backend/app/indicators/pipeline.py:1984` | `_load_recent_history()` | `symbol.is_in(symbols)` + `date >= cutoff` | **安全** |

### 2.6 因子研究 / 回测输入

| 文件:行 | 符号 | 行为 | 判定 |
| --- | --- | --- | --- |
| `backend/app/factor_research/financial_pit.py:99-120` | `_load_daily_panel()` | `symbol.is_in(symbols)` + 日期窗 | **安全** |
| `backend/app/backtest/entry_inputs.py:197-206` | 交易日历回退 | 遍历 `kline_daily` / `kline_daily_enriched` **分区目录名**补交易日 | **仅日期（污染）** |

### 2.7 服务层按日横截面聚合（最高风险）

| 文件:行 | 符号 | 行为 | 判定 |
| --- | --- | --- | --- |
| `backend/app/services/regime_builder.py:338-356` | `_compute_batch()` | `scan_parquet(parquet_glob(enriched_dir))` + 日期窗，**无 symbol 过滤** | **裸扫（污染）** |
| `backend/app/services/regime_builder.py:159-200` | `_aggregate_daily()` | `group_by("date")` 求 `total_count` / 涨跌家数 / 宽度 | **裸扫（污染）** |
| `backend/app/services/regime_builder.py:639-647` | `_enriched_dates()` | 枚举分区目录名 | **仅日期（污染）** |
| `backend/app/services/market_mainline.py:143-172` | 涨停主线 | 全 symbol 扫描涨停行 | **宇宙口径不一致**（全市场 vs 300，逐日不可比） |
| `backend/app/services/sector_rotation.py:114` | 板块轮动 | 以 `kline_daily` 做板块聚合 | **宇宙口径不一致** |
| `backend/app/extensions/market_access.py:133` | 市场可达性 | 读 `kline_daily` 目录 | 待逐个确认 |
| `backend/app/services/strategy_cache.py:59` | 每日 cache 路径 | 直接拼 `date=<as_of>/part.parquet`；若 `as_of` 命中异常日则返回全市场分区 | **条件污染** |

### 2.8 API / 状态端点

| 文件:行 | 符号 | 行为 | 判定 |
| --- | --- | --- | --- |
| `backend/app/api/data.py:196-202` | `_safe_aggregate_daily()` | 聚合 `kline_daily` | **裸扫（污染）** |
| `backend/app/api/data.py:240` | enriched 目录读取 | 目录级 | 待确认 |
| `backend/app/api/data.py:424` | `SELECT min(date), max(date)` | 只取首尾 | 不受影响 |
| `backend/app/api/data.py:557-558` | 数据集目录表 | 目录级 | 待确认 |
| `backend/app/api/data.py:727` | `EnrichedPublication` 状态 | 发布完整性 | 待确认 |
| `backend/app/api/kline.py:1135` | 日K查询 | 通常按 symbol 查询 | **安全**（按调用） |
| `backend/app/api/kline.py:2022` | enriched 目录 | 目录级 | 待确认 |
| `backend/app/api/ext_data.py:879` | `daily = data_dir / "kline_daily"` | 目录级 | 待确认 |

### 2.9 任务 / 运维

| 文件:行 | 符号 | 行为 | 判定 |
| --- | --- | --- | --- |
| `backend/app/jobs/daily_pipeline.py:461-463` / `926` / `979-980` | 日常管线 | 生成 / 修复 enriched | **写入路径** |
| `backend/app/services/extend_history.py:72` / `192` | 历史扩展 | 读 / 写 enriched | 需实现阶段确认 |
| `backend/app/services/daily_bootstrap.py:79-81` | 引导 | 读 daily / 写 enriched | **写入路径** |

### 2.10 研究脚本（不在 `backend/**`，但同样受影响）

| 文件:行 | 行为 | 判定 |
| --- | --- | --- |
| `scripts/research_r547_incremental_factor_screen.py:241` | 460 symbol `is_in` + 名单 inner join | **安全**（已实测 5570→299/300） |
| `scripts/research_r579_untested_price_factor_screen.py:425-465` | 显式排除 `2026-10-15` + 快照日按当日名单过滤 | **安全**（已显式处理） |
| `scripts/research_r530_unified_factor_library_mc.py:251` | 裸 glob，调用方随后 join 名单 | **条件安全** |
| `scripts/backtest_r166_weak_regime_factor_scan.py:51/95/153` | 裸 glob | **裸扫（污染）** |
| `scripts/probe_r194_ah.py:58`、`probe_r259_quality_rs_pullback.py:65`、`probe_r261_quality_low_lottery.py:67`、`research_factor_increment_p5.py:570` | 裸 glob | 需逐个确认 |
| `scripts/research_r579_window_extension_probe.py:58`、`research_r579_survivorship_disclosure.py:49` | 对整棵树做 manifest digest | **指纹级污染**（只影响输入哈希，不影响统计量） |
| `scripts/research_r568_net_margin_stability.py:808-831` | 对整棵树做 tree hash | **指纹级污染** |

> 说明：`research_r568` 这类「整树哈希」会把 6 个异常分区算进输入指纹。
> 这是**预期行为**（指纹必须覆盖磁盘真实字节），不要为了「看起来干净」而改哈希口径。

---

## 3. 提议的隔离 API（待主代理批准，尚未实现）

### 3.1 新增模块

`backend/app/data_quality/kline_partitions.py`（全新建，不修改现有 helper）：

```python
from __future__ import annotations
from dataclasses import dataclass
from datetime import date
from pathlib import Path
import polars as pl

@dataclass(frozen=True)
class QuarantinedPartition:
    date: date
    kind: str          # "non_trading_day" | "full_market_snapshot"
    reason: str
    discovered_at: date
    evidence_ref: str

# 正常分区的行数区间（实测 228–301，留安全余量）
NORMAL_ROW_BOUNDS: tuple[int, int] = (200, 400)

NON_TRADING_DAY_PARTITIONS: tuple[QuarantinedPartition, ...] = (
    QuarantinedPartition(
        date=date(2026, 10, 15),
        kind="non_trading_day",
        reason="非交易日残留：kline_index_daily 无该分区；r526 当日 0 成员；单行 002294.SZ，quote_ts=null",
        discovered_at=date(2026, 12, 4),
        evidence_ref="r579a_kline_integrity_audit_2026-12-04_result.json",
    ),
)

FULL_MARKET_SNAPSHOT_PARTITIONS: tuple[QuarantinedPartition, ...] = (
    QuarantinedPartition(date(2026, 10, 16), "full_market_snapshot", "全市场 5570 行，正常约 300 行", date(2026, 12, 4), "r579a_..."),
    QuarantinedPartition(date(2026, 10, 19), "full_market_snapshot", "全市场 5563 行", date(2026, 12, 4), "r579a_..."),
    QuarantinedPartition(date(2026, 10, 20), "full_market_snapshot", "全市场 5567 行", date(2026, 12, 4), "r579a_..."),
    QuarantinedPartition(date(2026, 10, 21), "full_market_snapshot", "全市场 5566 行", date(2026, 12, 4), "r579a_..."),
    QuarantinedPartition(date(2026, 10, 22), "full_market_snapshot", "全市场 5567 行", date(2026, 12, 4), "r579a_..."),
)

QUARANTINED: tuple[QuarantinedPartition, ...] = (
    NON_TRADING_DAY_PARTITIONS + FULL_MARKET_SNAPSHOT_PARTITIONS
)

# 两表共用同一份日期清单：实测两表分区集合与行数完全一致
_TABLE_ALIASES = {
    "kline_daily": "kline_daily",
    "kline_daily_enriched": "kline_daily",
    "kline_enriched": "kline_daily",
}

def quarantined_dates(table: str = "kline_daily_enriched") -> tuple[date, ...]:
    """返回该表需要隔离的日期（两表清单相同）。未知表名直接 raise，避免静默放行。"""

def quarantine_filter(table: str = "kline_daily_enriched") -> pl.Expr:
    """`~pl.col("date").is_in(quarantined_dates(table))`，可与其他过滤组合。"""

def scan_kline_safe(
    table: str,
    data_dir: Path,
    *,
    allow_quarantined: bool = False,
) -> pl.LazyFrame:
    """安全扫描入口。默认排除隔离分区；`allow_quarantined=True` 显式 opt-in。"""

def partition_rows(partition_dir: Path) -> int:
    """单分区行数（只读 metadata，不加载全部列）。"""

def invariant_violations(data_dir: Path, table: str) -> list[tuple[str, int]]:
    """返回「行数超出 NORMAL_ROW_BOUNDS 且不在 QUARANTINED 清单」的分区。

    这是测试钩子：正常情况下必须返回空列表。
    """
```

### 3.2 为什么这样设计

1. **清单是代码常量，不是配置文件**：隔离决策是**证据决定**的，必须随代码 review。
   若做成 `data/*.json`，任何人都能改数据绕过 review。
2. **两表共用清单**：统一管理，符合实测「两表 6 个分区完全一致」。
3. **默认排除 + 显式 opt-in**：与 `research_type` 的「明确声明」哲学一致；
   需要全市场快照的下游（如 PIT 面板重建）可以用 `allow_quarantined=True` 显式取得。
4. **不提供「删除 / 重写」API**：从 API 层面就杜绝静默改写历史分区字节。
5. **`invariant_violations()` 是唯一测试锚点**：新增污染分区会立刻让测试变红。

### 3.3 明确否决的方案

| 方案 | 否决理由 |
| --- | --- |
| 删除 `2026-10-15` 分区文件 | 违反「不得静默重写历史分区字节」；且不可追溯 |
| 把 5 个全市场快照「过滤到 300 只」后原地重写 | ①破坏不可变证据；②这 5 天是**唯一**包含历史成分的完整横截面，过滤到当前 300 只会丢掉历史成员，让 PIT 重建更差 |
| 在 `parquet_glob()` 里硬编码排除 | 会让 DuckDB 视图、运行时刷新、`manifest_digest` 全部隐式变义，无法 opt-in |
| 用 `data_integrity` 复用「快照」概念 | 语义不同：那是「盘中残留」，这是「宇宙规模」，混用会互相污染判据 |

---

## 4. 实现提案：接线位置与优先级

| 优先级 | 位置 | 改动 | 理由 |
| --- | --- | --- | --- |
| **P0** | `backend/app/services/regime_builder.py:338` `_compute_batch()` | 改用 `scan_kline_safe("kline_daily_enriched", ...)` | `group_by("date")` 的 `total_count` 会 300→5570（实测 18.6×） |
| **P0** | `backend/app/tickflow/repository.py:203-222` `_register_views()` | `kline_daily` / `kline_enriched` 视图改为「已过滤 date」的 SQL 视图 | 所有 SQL 消费者继承 |
| **P0** | `backend/app/backtest/engine.py:685` `load_panel()` | `symbols is None` 分支加隔离过滤 | 全宇宙回测会吃到 5570 行 |
| P1 | `backend/app/backtest/entry_inputs.py:197` | 交易日历回退跳过隔离日期 | 否则 `2026-10-15` 成为伪交易日 |
| P1 | `backend/app/tickflow/repository.py:2430`、`regime_builder.py:639` | 分区枚举跳过隔离日期 | 同上 |
| P1 | `backend/app/api/data.py:196-202`、`240`、`557`、`727` | 统计/覆盖率端点加隔离 | 行数统计会虚高 |
| P2 | `market_mainline.py`、`sector_rotation.py`、`market_access.py`、`strategy_cache.py` | 需先确认「全市场」是否本意；若是则显式 `allow_quarantined=True` 并记录 | 语义待定，不能盲改 |
| P2 | 新增 `scripts/research_*.py` | 一律通过 `scan_kline_safe()` 取数 | 新研究不再重复踩坑 |

**冻结的历史 runner（`research_r530` / `r547` / `r568` / `r579*`）一律不改**：
它们的字节被台账 `evidence_sha256` 绑定，改了会破坏不可变链。

---

## 5. 风险评估

| 风险 | 影响 | 缓解 |
| --- | --- | --- |
| 改 DuckDB 视图定义 | 所有 SQL 端点的行数变化；现有测试可能断言 5570 | 实现阶段先跑全量 `backend` 测试；逐项对比 `git diff` |
| 改 `load_panel()` | 全宇宙回测结果会变（这正是目的） | 显式 symbol 列表回测不受影响；变更需单独研究证据 |
| 改 `regime_builder` | 6 个日期的 regime 指标变化；`data/regime_history` 需要**单独**重建 | 重建属于数据产品变更，**本轮不做**，需单独审批 |
| `research_r568` 整树哈希 | 若隔离机制改变树内容会破坏哈希 | 隔离机制**不碰磁盘**，只过滤读取 → 哈希不变 |
| 新增模块不被引用 | 测试会绿但实际没接线 | 红测试 + 接线清单双保险；P0 三项必须同时落地 |
| 误把全市场快照当「坏数据」删掉 | 丢失唯一的完整 PIT 横截面 | 本文明确区分 `non_trading_day` 与 `full_market_snapshot` 两类语义 |

**硬红线**：
- 不得静默重写历史分区字节。
- 不得修改已发布研究结果（含 runner / result / markdown / sidecar）。
- 不得把 `full_market_snapshot` 标记为「无效」或从磁盘删除。
- 不得让隔离机制改变「整树 manifest 哈希」的口径（哈希必须反映真实字节）。

---

## 6. 红测试骨架

`backend/tests/test_kline_partition_quarantine.py`（新建，当前预期 **FAIL**）：

| 测试 | 断言 | 当前状态 |
| --- | --- | --- |
| `test_quarantine_module_is_implemented` | `app.data_quality.kline_partitions` 可导入 | **FAIL（未实现）** |
| `test_safe_scan_excludes_non_trading_day` | 安全扫描结果不含 `2026-10-15` | **FAIL** |
| `test_safe_scan_excludes_full_market_snapshots` | 安全扫描结果不含 5 个全市场快照日 | **FAIL** |
| `test_safe_scan_row_invariant` | 安全扫描每个日期行数 ∈ [200, 400] | **FAIL** |
| `test_daily_and_enriched_share_quarantine` | 两张表的隔离日期清单相同 | **FAIL** |
| `test_quarantine_does_not_touch_disk` | 隔离前后分区文件 mtime/sha256 不变 | **FAIL** |
| `test_opt_in_returns_full_market_snapshot` | `allow_quarantined=True` 能取到 5570 行 | **FAIL** |

失败信息统一为 `pytest.fail("kline_partition_quarantine 尚未实现（预期 RED）: ...")`，
便于 CI 一眼看出「这是待实现，不是回归」。
