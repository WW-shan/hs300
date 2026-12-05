# R579B2 alt 扩展表停更字段审计（只读）

- 研究类型：`attribution`
- 生成时间：2026-12-04T10:33:57+00:00
- 结论：`data_gap`
- 数据集：`data/ext_data/alt_hs300_v3_2026_12_02/timeseries`（2163 分区，2018-01-02 → 2026-12-02）

> **本审计未修改任何数据文件。** 只读取分区、统计 null 衰减，不删除、不重写、不移动。

## 1. 结构校验

- 每分区应为 459 行、110 列（含 `symbol`，无 `date` 列）。
- 结构异常分区数：0

## 2. 末分区（2026-12-02）字段状态

- 非健康字段数：**26** / 26
- 状态计数：{'stopped': 26}

> 「首次全空日」为该字段第一次在整个分区中全空的日期；对早期尚未开始发布的字段，该值等于数据集首个分区（2018-01-02），不代表当日突然停更。

| 字段 | 状态 | 首次全空日 | 最后有值日 | 非空分区数 | 全空分区数 |
| --- | --- | --- | --- | ---: | ---: |
| `ah_premium_chg_1m` | `stopped` | 2018-01-02 | 2026-10-16 | 2042 | 121 |
| `ah_premium_z` | `stopped` | 2018-01-02 | 2026-10-16 | 1829 | 334 |
| `beta_asymmetry_120d` | `stopped` | 2018-01-02 | 2026-11-20 | 2034 | 129 |
| `etf_share_chg_1m` | `stopped` | 2018-01-02 | 2026-12-01 | 1412 | 751 |
| `etf_share_chg_3m` | `stopped` | 2018-01-02 | 2026-12-01 | 1374 | 789 |
| `hs300_turnover_chg_20d` | `stopped` | 2018-01-02 | 2026-10-16 | 2082 | 81 |
| `hs300_turnover_chg_20d_ext2017` | `stopped` | 2026-12-02 | 2026-12-01 | 2162 | 1 |
| `hs300_turnover_z` | `stopped` | 2018-01-02 | 2026-10-16 | 1887 | 276 |
| `hs300_turnover_z_ext2017` | `stopped` | 2026-12-02 | 2026-12-01 | 2162 | 1 |
| `hsi_rel_hs300_20d` | `stopped` | 2018-01-02 | 2026-11-20 | 2134 | 29 |
| `idio_vol_20d_low` | `stopped` | 2018-01-02 | 2026-11-20 | 2134 | 29 |
| `idio_vol_40d_low` | `stopped` | 2018-01-02 | 2026-11-20 | 2114 | 49 |
| `idio_vol_60d_low` | `stopped` | 2018-01-02 | 2026-11-20 | 2094 | 69 |
| `if_net_short_chg_1m` | `stopped` | 2018-01-02 | 2026-10-16 | 1365 | 798 |
| `m1_m2_scissors_chg_1m` | `stopped` | 2026-11-16 | 2026-11-13 | 2150 | 13 |
| `margin_safety_chg_20d` | `stopped` | 2018-01-02 | 2026-10-16 | 2082 | 81 |
| `margin_safety_z` | `stopped` | 2018-01-02 | 2026-10-16 | 2082 | 81 |
| `market_down_beta_60d_low` | `stopped` | 2018-01-02 | 2026-11-20 | 2094 | 69 |
| `market_skew_60d_low` | `stopped` | 2018-01-02 | 2026-11-20 | 2094 | 69 |
| `nh_nl_diff_20d` | `stopped` | 2018-01-02 | 2026-10-16 | 2060 | 103 |
| `nh_nl_diff_z` | `stopped` | 2018-01-02 | 2026-10-16 | 1887 | 276 |
| `northbound_net_buy_20d` | `stopped` | 2024-08-19 | 2024-08-16 | 1609 | 554 |
| `price_delay_60d` | `stopped` | 2018-01-02 | 2026-11-20 | 2093 | 70 |
| `shibor_tightness_z` | `stopped` | 2018-01-02 | 2026-10-16 | 2082 | 81 |
| `top30_amount_share_z` | `stopped` | 2018-01-02 | 2026-10-16 | 1887 | 276 |
| `turnover_hhi_z` | `stopped` | 2018-01-02 | 2026-10-16 | 1887 | 276 |

## 3. 按最后有值日分组

- `2024-08-16`（1）：`northbound_net_buy_20d`
- `2026-10-16`（12）：`ah_premium_chg_1m`, `ah_premium_z`, `hs300_turnover_chg_20d`, `hs300_turnover_z`, `if_net_short_chg_1m`, `margin_safety_chg_20d`, `margin_safety_z`, `nh_nl_diff_20d`, `nh_nl_diff_z`, `shibor_tightness_z`, `top30_amount_share_z`, `turnover_hhi_z`
- `2026-11-13`（1）：`m1_m2_scissors_chg_1m`
- `2026-11-20`（8）：`beta_asymmetry_120d`, `hsi_rel_hs300_20d`, `idio_vol_20d_low`, `idio_vol_40d_low`, `idio_vol_60d_low`, `market_down_beta_60d_low`, `market_skew_60d_low`, `price_delay_60d`
- `2026-12-01`（4）：`etf_share_chg_1m`, `etf_share_chg_3m`, `hs300_turnover_chg_20d_ext2017`, `hs300_turnover_z_ext2017`

## 4. 全空字段数变化点

### 4.1 全列口径（109 个数据列，设计文档 §4 采用）

| 日期 | 全空字段数 |
| --- | ---: |
| 2018-01-02 | 67 |
| 2018-01-29 | 66 |
| 2018-01-30 | 61 |
| 2018-03-01 | 57 |
| 2018-03-05 | 56 |
| 2018-03-06 | 55 |
| 2018-04-02 | 54 |
| 2018-04-03 | 47 |
| 2018-04-04 | 46 |
| 2018-04-10 | 45 |
| 2018-05-02 | 44 |
| 2018-05-04 | 43 |
| 2018-07-03 | 42 |
| 2018-07-17 | 48 |
| 2018-08-01 | 42 |
| 2019-01-02 | 37 |
| 2019-04-01 | 36 |
| 2020-01-06 | 33 |
| 2020-01-13 | 29 |
| 2020-04-09 | 28 |
| 2020-07-20 | 27 |
| 2021-01-05 | 26 |
| 2021-01-28 | 25 |
| 2021-02-01 | 24 |
| 2021-02-18 | 22 |
| 2021-03-01 | 21 |
| 2021-04-01 | 20 |
| 2021-05-06 | 18 |
| 2021-05-17 | 15 |
| 2021-05-31 | 14 |
| 2021-06-01 | 13 |
| 2021-06-02 | 11 |
| 2021-06-15 | 12 |
| 2021-06-28 | 10 |
| 2021-07-12 | 12 |
| 2021-08-02 | 10 |
| 2021-08-16 | 12 |
| 2021-08-30 | 10 |
| 2021-09-13 | 12 |
| 2021-10-08 | 10 |
| 2021-10-15 | 12 |
| 2021-11-01 | 10 |
| 2021-11-15 | 12 |
| 2021-11-29 | 10 |
| 2021-12-13 | 12 |
| 2022-01-04 | 10 |
| 2022-01-17 | 12 |
| 2022-02-07 | 10 |
| 2022-02-14 | 12 |
| 2022-02-28 | 10 |
| 2022-03-14 | 12 |
| 2022-03-28 | 10 |
| 2022-04-11 | 12 |
| 2022-05-05 | 0 |
| 2022-05-16 | 2 |
| 2022-05-30 | 0 |
| 2022-06-13 | 2 |
| 2022-06-27 | 0 |
| 2022-07-11 | 2 |
| 2022-08-01 | 0 |
| 2022-08-15 | 2 |
| 2022-08-29 | 0 |
| 2022-09-13 | 2 |
| 2022-10-10 | 0 |
| 2022-10-17 | 2 |
| 2022-10-31 | 0 |
| 2022-11-14 | 2 |
| 2022-11-28 | 0 |
| 2022-12-12 | 2 |
| 2023-01-03 | 0 |
| 2023-01-16 | 2 |
| 2023-01-30 | 0 |
| 2023-02-06 | 2 |
| 2023-02-27 | 0 |
| 2023-03-13 | 2 |
| 2023-04-03 | 0 |
| 2023-04-17 | 2 |
| 2023-05-04 | 0 |
| 2023-05-15 | 2 |
| 2023-05-29 | 0 |
| 2023-06-12 | 2 |
| 2023-07-03 | 0 |
| 2023-07-17 | 2 |
| 2023-07-31 | 0 |
| 2023-08-14 | 2 |
| 2023-08-28 | 0 |
| 2023-09-11 | 2 |
| 2023-10-09 | 0 |
| 2023-10-13 | 2 |
| 2023-10-30 | 0 |
| 2023-11-13 | 2 |
| 2023-11-27 | 0 |
| 2023-12-11 | 2 |
| 2024-01-02 | 0 |
| 2024-01-15 | 2 |
| 2024-01-29 | 0 |
| 2024-02-19 | 2 |
| 2024-02-26 | 0 |
| 2024-03-11 | 2 |
| 2024-04-01 | 0 |
| 2024-04-15 | 2 |
| 2024-05-06 | 0 |
| 2024-05-15 | 2 |
| 2024-06-03 | 0 |
| 2024-06-17 | 2 |
| 2024-07-01 | 0 |
| 2024-07-15 | 2 |
| 2024-07-29 | 0 |
| 2024-08-12 | 2 |
| 2024-08-19 | 3 |
| 2024-09-02 | 1 |
| 2024-09-18 | 3 |
| 2024-10-08 | 1 |
| 2024-10-15 | 3 |
| 2024-10-28 | 1 |
| 2024-11-11 | 3 |
| 2024-12-02 | 1 |
| 2024-12-16 | 3 |
| 2024-12-30 | 1 |
| 2025-01-13 | 3 |
| 2025-02-05 | 1 |
| 2025-02-11 | 3 |
| 2025-03-03 | 1 |
| 2025-03-17 | 3 |
| 2025-03-31 | 1 |
| 2025-04-14 | 3 |
| 2025-05-06 | 1 |
| 2025-05-15 | 3 |
| 2025-06-03 | 1 |
| 2025-06-16 | 3 |
| 2025-06-30 | 1 |
| 2025-07-14 | 3 |
| 2025-07-28 | 1 |
| 2025-08-11 | 3 |
| 2025-09-01 | 1 |
| 2025-09-15 | 3 |
| 2025-10-09 | 1 |
| 2025-10-15 | 3 |
| 2025-11-03 | 1 |
| 2025-11-17 | 3 |
| 2025-12-01 | 1 |
| 2025-12-15 | 3 |
| 2026-01-05 | 1 |
| 2026-01-15 | 3 |
| 2026-02-02 | 1 |
| 2026-02-24 | 3 |
| 2026-03-02 | 1 |
| 2026-03-16 | 3 |
| 2026-03-30 | 1 |
| 2026-04-13 | 3 |
| 2026-05-06 | 1 |
| 2026-05-15 | 3 |
| 2026-06-01 | 1 |
| 2026-06-15 | 3 |
| 2026-06-29 | 1 |
| 2026-07-13 | 3 |
| 2026-08-03 | 1 |
| 2026-08-17 | 3 |
| 2026-08-31 | 1 |
| 2026-09-14 | 3 |
| 2026-10-08 | 1 |
| 2026-10-15 | 21 |
| 2026-10-16 | 1 |
| 2026-10-19 | 13 |
| 2026-10-26 | 15 |
| 2026-11-02 | 13 |
| 2026-11-16 | 16 |
| 2026-11-23 | 24 |
| 2026-11-30 | 22 |
| 2026-12-02 | 26 |

指定日期：

| 日期 | 全空字段数（全列） |
| --- | ---: |
| 2026-11-05 | 13 |
| 2026-11-06 | 13 |
| 2026-11-13 | 13 |
| 2026-11-20 | 16 |
| 2026-12-01 | 22 |
| 2026-12-02 | 26 |

### 4.2 26 个停更字段口径

| 日期 | 全空停更字段数 |
| --- | ---: |
| 2018-01-02 | 22 |
| 2018-01-30 | 20 |
| 2018-03-01 | 16 |
| 2018-03-06 | 15 |
| 2018-04-02 | 14 |
| 2018-04-03 | 11 |
| 2018-04-04 | 10 |
| 2018-05-02 | 9 |
| 2018-07-03 | 8 |
| 2018-07-17 | 14 |
| 2018-08-01 | 8 |
| 2019-01-02 | 4 |
| 2019-04-01 | 3 |
| 2021-02-01 | 2 |
| 2021-03-01 | 1 |
| 2021-04-01 | 0 |
| 2024-08-19 | 1 |
| 2026-10-15 | 9 |
| 2026-10-16 | 1 |
| 2026-10-19 | 13 |
| 2026-11-16 | 14 |
| 2026-11-23 | 22 |
| 2026-12-02 | 26 |

## 5. R578 13 因子列 null 对照

| factor id | source field | 2026-11-05 null | 2026-11-20 null | 相同 |
| --- | --- | ---: | ---: | --- |
| `ext_alt_hs300_dividend_yield` | `dividend_yield` | 180/459 | 180/459 | True |
| `ext_alt_hs300_fund_holding_ratio_low` | `fund_holding_ratio_low` | 269/459 | 269/459 | True |
| `ext_alt_hs300_holder_top10_share_chg_qoq` | `holder_top10_share_chg_qoq` | 36/459 | 36/459 | True |
| `ext_alt_hs300_holder_top10_share_chg_yoy` | `holder_top10_share_chg_yoy` | 3/459 | 3/459 | True |
| `ext_alt_hs300_lhb_event_count_20d_low` | `lhb_event_count_20d_low` | 0/459 | 0/459 | True |
| `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | `lhb_inst_net_buy_ratio_20d` | 0/459 | 0/459 | True |
| `ext_alt_hs300_short_ratio_low` | `short_ratio_low` | 274/459 | 274/459 | True |
| `ext_alt_hs300_idio_vol_20d_low` | `idio_vol_20d_low` | 160/459 | 160/459 | True |
| `ext_alt_hs300_idio_vol_40d_low` | `idio_vol_40d_low` | 160/459 | 160/459 | True |
| `ext_alt_hs300_idio_vol_60d_low` | `idio_vol_60d_low` | 160/459 | 160/459 | True |
| `ext_alt_hs300_vol_of_vol_20d_low` | `vol_of_vol_20d_low` | 160/459 | 160/459 | True |
| `ext_alt_hs300_vol_of_vol_60d_low` | `vol_of_vol_60d_low` | 160/459 | 160/459 | True |
| `ext_alt_hs300_cs_spread_60d` | `cs_spread_60d` | 160/459 | 160/459 | True |

## 6. 重建可行性分级

- **本地可重建**（1）：`shibor_tightness_z`
- **依赖成员名单**（6）：`turnover_hhi_z`, `top30_amount_share_z`, `hs300_turnover_z`, `hs300_turnover_chg_20d`, `nh_nl_diff_20d`, `nh_nl_diff_z`
- **需外部重采**（19）：`ah_premium_chg_1m`, `ah_premium_z`, `margin_safety_chg_20d`, `margin_safety_z`, `if_net_short_chg_1m`, `etf_share_chg_1m`, `etf_share_chg_3m`, `hs300_turnover_chg_20d_ext2017`, `hs300_turnover_z_ext2017`, `beta_asymmetry_120d`, `hsi_rel_hs300_20d`, `market_down_beta_60d_low`, `market_skew_60d_low`, `price_delay_60d`, `idio_vol_20d_low`, `idio_vol_40d_low`, `idio_vol_60d_low`, `northbound_net_buy_20d`, `m1_m2_scissors_chg_1m`

26 个字段是否全部被分级：**True**

- 本地依赖探针：{'shibor_tightness_z': {'macro_file_exists': True, 'macro_path': 'data/research/macro/shibor.parquet'}}
- 成员名单来源：{'r387_membership_exists': True, 'r526_membership_exists': True}
- 必需但缺失的路径：{'data/research/r194_ah': {'exists': False}, 'data/research/r178_margin_account': {'exists': False}}

## 7. 本地宏观快照清单

| 文件 | 行数 | 列数 | 日期列 | 范围 |
| --- | ---: | ---: | --- | --- |
| `data/research/macro/bond_10y.parquet` | 2370 | 13 | 日期 | 2018-01-02 → 2026-11-20 |
| `data/research/macro/cpi.parquet` | 226 | 5 | 日期 | 2008-02-09 → 2026-11-09 |
| `data/research/macro/lhb.parquet` | 390 | 21 | 上榜日 | 2026-10-08 → 2026-10-14 |
| `data/research/macro/margin_sse.parquet` | 2000 | 7 | 信用交易日期 | 20180713 → 20261014 |
| `data/research/macro/money_supply.parquet` | 226 | 10 | 月份 | 2008年01月份 → 2026年10月份 |
| `data/research/macro/northbound.parquet` | 2770 | 13 | 日期 | 2014-11-17 → 2026-10-16 |
| `data/research/macro/pmi.parquet` | 227 | 5 | 日期 | 2008-01-31 → 2026-11-30 |
| `data/research/macro/ppi.parquet` | 250 | 5 | 日期 | 2006-02-09 → 2026-11-09 |
| `data/research/macro/shibor.parquet` | 2405 | 17 | 日期 | 2015-05-08 → 2026-11-13 |
| `data/research/macro/shrzgm.parquet` | 136 | 9 | 月份 | 201501 → 202604 |

## 8. 输入绑定

- `ext_timeseries_inventory_sha256`：`195bcb20e4e3c5ba2d66f7574b21d3bd49df5a4742b4fd6b2ab006e4a72ae9f8`
- `ext_timeseries_partitions`：`2163`

## 9. 已知限制

- Null decay describes the stored dataset; it does not prove why upstream stopped publishing a field.
- Rebuild feasibility is a static dependency check, not a successful reconstruction.
- The audit binds the versioned dataset path alt_hs300_v3_2026_12_02; other versions are not compared.
- Republication R579B2 supersedes ledger record lr_bd93c8517cd1319d606545c2 (R579B). The original immutable publication was overwritten in place when the mandatory contract declarations were added; its ledger-bound result sha256 40c0ab9f062218d341af9d784ebac579423ce0213c42a8eee97c25b3a384bd57 is unrecoverable, and the bytes currently at the old path hash 2c388cce7001add2f07693e46bf1fa951078fe59563d1b405aa61d5281094ec6. This dated artifact re-binds the same audit findings; no metric value changed.

## 10. 复现

```bash
backend/.venv/bin/python scripts/research_r579_ext_field_decay_audit.py --run
```
