# R579A2 K 线分区完整性审计（只读）

- 研究类型：`attribution`
- 生成时间：2026-12-04T10:33:31+00:00
- 结论：`data_gap`

> **本审计未修改任何数据文件。** 只读取分区、统计行数与分类，不删除、不重写、不移动。

## 1. 分类规则

| 分类 | 判定 |
| --- | --- |
| `full_market_snapshot` | rows > 400 |
| `non_trading_day` | partition date is absent from data/kline_index_daily while still inside the index store's observed date range |
| `suspicious_partial` | rows < 200 |
| `calendar_coverage_gap` | partition date is later than the last date in data/kline_index_daily |
| `date_mismatch` | partition name does not match the values in its date column |
| `normal` | otherwise |

优先级：`full_market_snapshot` → `non_trading_day` → `suspicious_partial` → `date_mismatch` → `normal`。

## 2. 汇总

| 存储 | 分区数 | 日期范围 | 最小行数 | 最大行数 | 分类计数 |
| --- | ---: | --- | ---: | ---: | --- |
| `kline_daily` | 2163 | 2018-01-02 → 2026-12-02 | 1 | 5570 | {'full_market_snapshot': 5, 'non_trading_day': 1, 'normal': 2157} |
| `kline_daily_enriched` | 2163 | 2018-01-02 → 2026-12-02 | 1 | 5570 | {'full_market_snapshot': 5, 'non_trading_day': 1, 'normal': 2157} |

已知 6 个异常分区是否全部被检出：**True**。

日历覆盖缺口（index store 落后于股票 store，**不是**非交易日）：
- `kline_daily`：['2026-11-23', '2026-11-24', '2026-11-25', '2026-11-26', '2026-11-27', '2026-11-30', '2026-12-01', '2026-12-02']
- `kline_daily_enriched`：['2026-11-23', '2026-11-24', '2026-11-25', '2026-11-26', '2026-11-27', '2026-11-30', '2026-12-01', '2026-12-02']

## 3. 异常分区诊断

| 日期 | kline_daily 行数 | enriched 行数 | 成员交集 | 非成员数 | index 分区 |
| --- | ---: | ---: | ---: | ---: | --- |
| 2026-10-15 | 1 | 1 | 1 | 0 | False (None) |
| 2026-10-16 | 5570 | 5570 | 300 | 5270 | True (562) |
| 2026-10-19 | 5563 | 5563 | 300 | 5263 | True (560) |
| 2026-10-20 | 5567 | 5567 | 300 | 5267 | True (562) |
| 2026-10-21 | 5566 | 5566 | 300 | 5266 | True (562) |
| 2026-10-22 | 5567 | 5567 | 300 | 5267 | True (561) |

### 3.1 每分区 symbol 样例

- `2026-10-15`：columns=8，symbol 样例 ['002294.SZ']，非成员样例 []
- `2026-10-16`：columns=9，symbol 样例 ['000001.SZ', '000002.SH', '000002.SZ', '000006.SZ', '000007.SZ', '000008.SZ', '000009.SZ', '000010.SZ', '000011.SZ', '000012.SZ']，非成员样例 ['000002.SH', '000006.SZ', '000007.SZ', '000008.SZ', '000009.SZ', '000010.SZ', '000011.SZ', '000012.SZ', '000014.SZ', '000017.SZ']
- `2026-10-19`：columns=8，symbol 样例 ['000001.SZ', '000002.SZ', '000006.SZ', '000007.SZ', '000008.SZ', '000009.SZ', '000010.SZ', '000011.SZ', '000012.SZ', '000014.SZ']，非成员样例 ['000006.SZ', '000007.SZ', '000008.SZ', '000009.SZ', '000010.SZ', '000011.SZ', '000012.SZ', '000014.SZ', '000017.SZ', '000019.SZ']
- `2026-10-20`：columns=8，symbol 样例 ['000001.SZ', '000002.SZ', '000006.SZ', '000007.SZ', '000008.SZ', '000009.SZ', '000010.SZ', '000011.SZ', '000012.SZ', '000014.SZ']，非成员样例 ['000006.SZ', '000007.SZ', '000008.SZ', '000009.SZ', '000010.SZ', '000011.SZ', '000012.SZ', '000014.SZ', '000017.SZ', '000019.SZ']
- `2026-10-21`：columns=8，symbol 样例 ['000001.SZ', '000002.SZ', '000006.SZ', '000007.SZ', '000008.SZ', '000009.SZ', '000010.SZ', '000011.SZ', '000012.SZ', '000014.SZ']，非成员样例 ['000006.SZ', '000007.SZ', '000008.SZ', '000009.SZ', '000010.SZ', '000011.SZ', '000012.SZ', '000014.SZ', '000017.SZ', '000019.SZ']
- `2026-10-22`：columns=8，symbol 样例 ['000001.SZ', '000002.SZ', '000006.SZ', '000007.SZ', '000008.SZ', '000009.SZ', '000010.SZ', '000011.SZ', '000012.SZ', '000014.SZ']，非成员样例 ['000006.SZ', '000007.SZ', '000008.SZ', '000009.SZ', '000010.SZ', '000011.SZ', '000012.SZ', '000014.SZ', '000017.SZ', '000019.SZ']

## 4. 两库一致性

- 比较分区数：2163
- 行数/符号数不一致：0
- 仅 kline_daily 有：[]
- 仅 enriched 有：[]

## 5. 代码替代探针（601059.SH / 002294.SZ）

| 日期 | 601059.SH (daily) | 002294.SZ (daily) | 601059.SH (enriched) | 002294.SZ (enriched) |
| --- | --- | --- | --- | --- |
| 2026-10-08 | missing | present | missing | present |
| 2026-10-09 | missing | present | missing | present |
| 2026-10-10 | missing | missing | missing | missing |
| 2026-10-11 | missing | missing | missing | missing |
| 2026-10-12 | missing | present | missing | present |
| 2026-10-13 | missing | present | missing | present |
| 2026-10-14 | missing | present | missing | present |
| 2026-10-15 | missing | present | missing | present |
| 2026-10-16 | missing | present | missing | present |

## 6. 输入绑定

- `current_members_sha256`：`26f6ed17b2a439a3d737fb8dbcf68dc5094ea34d9fc0600f25e154dea11c7a76`
- `kline_daily_inventory_sha256`：`187df4bd42f640627f23a8878c35562a6086ab0700f2d81fdc34b2926db58c3b`
- `kline_daily_inventory_partitions`：`2163`
- `kline_daily_enriched_inventory_sha256`：`3d567c933d3c58a107e1f34f0d03ee4f6c51981c902a70584a3194fcbaa62b77`
- `kline_daily_enriched_inventory_partitions`：`2163`
- `kline_index_daily_inventory_sha256`：`cb4cdb04794731dd5c2bb64776eed01ae2e8b810cc674b73de9efa111e940f74`
- `kline_index_daily_inventory_partitions`：`2154`

## 7. 已知限制

- This audit classifies partitions; it does not repair or quarantine them.
- The non_trading_day rule relies on data/kline_index_daily as the trading calendar proxy.
- Deeper data lineage (who wrote the 2026-10-16..2026-10-22 full-market partitions) is not established here.
- Republication R579A2 supersedes ledger record lr_408798470682604709fd103a (R579A). The original immutable publication was overwritten in place when the mandatory contract declarations were added; its ledger-bound result sha256 ac38e21f38163aef954d2f155c3e8f5476296e1bd45acffe62713801d7554377 is unrecoverable, and the bytes currently at the old path hash 815a940be770c17cb56f06881da129f7db7100c0ac1abab1882d3abf4a5e7c8f. This dated artifact re-binds the same audit findings; no metric value changed.

## 8. 复现

```bash
backend/.venv/bin/python scripts/research_r579_kline_integrity_audit.py --run
```
