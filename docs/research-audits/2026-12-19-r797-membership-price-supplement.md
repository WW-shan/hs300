# R797 历史成员价格补齐（2026-12-19）

## 为什么补

R381 的 `data/research/r381_membership/daily_snapshots.parquet` 覆盖 460 个历史成员代码（2020-12-31 .. 2026-11-05），但本地 `data/kline_daily_enriched` 在 2026 年之前只覆盖 300 个 symbol：另外 160 个历史成员（含被剔除、退市股）没有 2026 年前价格，造成 R793 历史成分重组事件筛选的剔除样本只有 10/105 个事件具备 20 日有效价格（coverage_limited），也放大了固定池幸存者偏差（R790 实测 +5.56pp/年）。

按 [research-standard.md §1.7](../research-standard.md)（用户 2026-12-18 批准的历史数据补齐），只补**历史**日线，不做向前/实时采集、不做定时任务、不改冻结证据。

## 数据源与口径

- 接口：`akshare 1.19.1` 的 `stock_zh_a_hist_tx`（腾讯证券）；
- 时间窗：2020-12-31 .. 2026-11-05（脚本参数 `start_date=20201231`、`end_date=20261105`）；
- 取数口径：`adjust="hfq"`（后复权）+ `adjust=""`（不复权收盘价 `raw_close`）；
- 复权口径：腾讯逐年的 `qfq` 请求会逐年重新基准（甚至出现负价），不可用；`hfq` 跨年一致，再按最后一日 `raw_close / hfq_close` 锚定成“最新价 = 不复权价”的 qfq 等价序列（`close == raw_close` 于 2026-11-05）；
- 成交量：统一为“手”。按成交额与未复权收盘价推断单位，比例在 0.5–2 时按股数除以 100，比例在 50–200 时按手数保留；单位不明确的行隔离并写入新生成清单。现有 220,873 行快照复核后无比例异常行；
- 每只 symbol 的字段：`symbol, date, open, high, low, close, volume, amount, raw_close`。

## 覆盖与结果

| 项 | 值 |
|---|---|
| requested / fetched | 160 / 160（0 失败） |
| 行数 | 220,873 |
| 日期范围 | 2020-12-31 .. 2026-11-05 |
| 每 symbol 行数 | 163 .. 1,415 |
| 提前结束（<2026-11-05） | 10 只（退市/长期停牌） |
| `part.parquet` SHA-256 | `7dd80ab3cadb5bc274226882d0ca6aa2db30c01716b051492535ef305991845b` |

补齐后对 R793 覆盖的重算（同一事件定义，`start=2022-05-05, end=2025-11-05`）：

| 事件 | 补齐前（20 日有效） | 补齐后（20 日有效） |
|---|---:|---:|
| 剔除 removal | 10 / 105 | **102 / 105** |
| 纳入 addition | 71 / 105 | **104 / 105** |

## 文件与复现

- 抓取脚本：`scripts/fetch_r797_membership_price_supplement.py`（`--force` 才可覆盖；每次写 manifest + sha256 sidecar）
- 快照：`data/research/r797_membership_price_supplement/part.parquet`、`manifest.json`、及同名 `.sha256`
- 测试：`backend/tests/test_r797_membership_price_supplement.py`
- `.gitignore` 已为 `data/research/r797_membership_price_supplement/` 加例外，快照随仓库版本化。

## 限制

- R381 `daily_snapshots` 是 reconstruction_proxy，不是严格历史 vintage 或官方实时公告；补齐只解决“价格缺失”，不把成员快照升级为 strict PIT。
- 复权序列由腾讯 `hfq` 派生；它与项目 `adj_factor` 管道（只覆盖当前 295 只）的调整口径可能有小幅差异；`raw_close` 与本地 enriched 的未复权价一致。
- 补齐后的 R793 重跑必须另立新预注册（不得改冻结的 R793 结果），并保留“coverage 仍非 100%”的披露。
- 历史数据补齐不构成独立前向 OOS。
