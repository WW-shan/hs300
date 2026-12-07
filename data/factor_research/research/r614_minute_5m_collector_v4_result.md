# R614 前向 5 分钟数据采集基础设施

## 结论

- 合同结论：`watch_only`。
- 本轮只验证采集、标准化、原子分区、质量门禁、成员快照与日志链，不计算因子、IC、收益或策略准入。
- 未生成订单、纸面目标、active version 或生产配置。

## 采集结果

- 区间：`2026-10-09` 至 `2026-12-07`。
- 标的池：`ever`，460 只。
- 采集日数：42；总行数：886,027；失败观测：432。
- 加权失败率：2.2360%；日均失败率：2.2360%；最大日失败率：2.3913%。
- 存储量：17,426,316 B（16.6190 MiB）；压缩：`ZSTD`。
- 数据集树 SHA-256：`915a53e2fe30d206be1fd4ac804d103192f50261a767fcd9e5dde8befba2ff47`。
- 状态分布：{"complete": 40, "partial_intraday": 1, "partial_source_boundary": 1}。

## 每日质量摘要

| 日期 | 行数 | 失败 | 失败率 | 状态 |
| --- | ---: | ---: | ---: | --- |
| 2026-10-09 | 6,197 | 10 | 2.17% | `partial_source_boundary` |
| 2026-10-12 | 21,600 | 10 | 2.17% | `complete` |
| 2026-10-13 | 21,600 | 10 | 2.17% | `complete` |
| 2026-10-14 | 21,600 | 10 | 2.17% | `complete` |
| 2026-10-15 | 21,600 | 10 | 2.17% | `complete` |
| 2026-10-16 | 21,600 | 10 | 2.17% | `complete` |
| 2026-10-19 | 21,552 | 11 | 2.39% | `complete` |
| 2026-10-20 | 21,600 | 10 | 2.17% | `complete` |
| 2026-10-21 | 21,600 | 10 | 2.17% | `complete` |
| 2026-10-22 | 21,600 | 10 | 2.17% | `complete` |
| 2026-10-23 | 21,600 | 10 | 2.17% | `complete` |
| 2026-10-26 | 21,600 | 10 | 2.17% | `complete` |
| 2026-10-27 | 21,600 | 10 | 2.17% | `complete` |
| 2026-10-28 | 21,600 | 10 | 2.17% | `complete` |
| 2026-10-29 | 21,600 | 10 | 2.17% | `complete` |
| 2026-10-30 | 21,600 | 10 | 2.17% | `complete` |
| 2026-11-02 | 21,552 | 11 | 2.39% | `complete` |
| 2026-11-03 | 21,552 | 11 | 2.39% | `complete` |
| 2026-11-04 | 21,552 | 11 | 2.39% | `complete` |
| 2026-11-05 | 21,552 | 11 | 2.39% | `complete` |
| 2026-11-06 | 21,552 | 11 | 2.39% | `complete` |
| 2026-11-09 | 21,552 | 11 | 2.39% | `complete` |
| 2026-11-10 | 21,552 | 11 | 2.39% | `complete` |
| 2026-11-11 | 21,552 | 11 | 2.39% | `complete` |
| 2026-11-12 | 21,552 | 11 | 2.39% | `complete` |
| 2026-11-13 | 21,552 | 11 | 2.39% | `complete` |
| 2026-11-16 | 21,600 | 10 | 2.17% | `complete` |
| 2026-11-17 | 21,600 | 10 | 2.17% | `complete` |
| 2026-11-18 | 21,600 | 10 | 2.17% | `complete` |
| 2026-11-19 | 21,600 | 10 | 2.17% | `complete` |
| 2026-11-20 | 21,600 | 10 | 2.17% | `complete` |
| 2026-11-23 | 21,599 | 10 | 2.17% | `complete` |
| 2026-11-24 | 21,600 | 10 | 2.17% | `complete` |
| 2026-11-25 | 21,600 | 10 | 2.17% | `complete` |
| 2026-11-26 | 21,600 | 10 | 2.17% | `complete` |
| 2026-11-27 | 21,600 | 10 | 2.17% | `complete` |
| 2026-11-30 | 21,600 | 10 | 2.17% | `complete` |
| 2026-12-01 | 21,600 | 10 | 2.17% | `complete` |
| 2026-12-02 | 21,600 | 10 | 2.17% | `complete` |
| 2026-12-03 | 21,552 | 11 | 2.39% | `complete` |
| 2026-12-04 | 21,600 | 10 | 2.17% | `complete` |
| 2026-12-07 | 16,407 | 10 | 2.17% | `partial_intraday` |

## 成员快照与日志

- 成员快照数：42；PIT：32；非 PIT 代理：10。
- 成员 manifest SHA-256：`ab79dc88803563c0167e0d1e6243f3c57d00127963e1fb2b47c0654766682a00`。
- 采集日志：`data/research/r614_minute_5m/collection_log.jsonl`，42 条，末尾 record hash `938533e227506789a73248eaff1787f178213df08ffd79bb7e015b641f125071`。
- 采集日志 SHA-256：`1beea481384dc8299ed2ae4c496a0a18011158ec6dadc9a4f41b212f586d49b8`。

## 门禁

- 总体：`pass`。
- `collection_log_chain_complete`：`pass`。
- `fail_closed_validation_effective`：`pass`。
- `idempotent_partition_writes`：`pass`。
- `membership_snapshot_per_date`：`pass`。
- `no_empty_dates`：`pass`。
- `partition_schema_exact`：`pass`。
- `partition_zstd`：`pass`。

## Known limits

- The free Sina 5-minute source exposes only about 42 trading days.
- The 2026-10-09 boundary day is source-depth truncated and is not a full session.
- The 2026-12-07 collection occurred before 15:00 CST and is partial_intraday.
- The 42-day history base is insufficient for factor training or IC inference.
- At least 250 forward trading days must be accumulated before formal factor testing.
- 5-minute OHLCV does not reveal true active buy/sell direction.
- Call-auction history requires a separate forward collector.
- r387 supplies daily PIT membership through 2026-11-20; isolated r387 source gaps and later backfill dates use explicitly non-PIT current-member proxies, never relabelled as PIT.
- Free upstream endpoints may change, throttle, or fail without SLA.
- R614 is non-return infrastructure and produces no factor, IC, return, Sharpe, drawdown or strategy admission conclusion.

## Negative knowledge

- No 2022-2025 5-minute training window can be fabricated from the free source.
- No daily PIT membership snapshot is fabricated for dates without an available PIT source; those rows are marked non-PIT proxies.
- Missing bars are never filled with zero prices or zero volume.
- Today's intraday partition must not be used as a completed 48-bar session.
- R614 does not promote any factor candidate or trading strategy.
