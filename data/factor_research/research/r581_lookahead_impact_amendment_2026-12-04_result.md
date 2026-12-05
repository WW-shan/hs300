# R581-LA 月度差分前视缺陷影响评估

> 只读归因审计。本审计未修改任何数据文件、未修改任何已发布结果字节。

## 缺陷与修复

- 字段：`m1_m2_scissors_chg_1m`
- 根因：shift(1) evaluated before sort('effective_date')
- 最小修复：move .sort('effective_date') before .shift(1)
- legacy 同型缺陷：`scripts/_r265_build_alt_factor_data_r131.py`（台账绑定：False）

## 复现自校验

| 项 | 值 |
| --- | ---: |
| 复现缺陷序列 vs 存储列（非空交集） | 2150 |
| 数值不一致 | 0 |
| 空值形状不一致 | 0 |
| 最大绝对差 | 0.0 |

## R576 条件 IC（该 conditioner）

| 项 | 缺陷（已发布） | 修复后 |
| --- | ---: | ---: |
| threshold | 0.2 | -0.3 |
| macro_p | 0.68831165 | 0.012987000000000002 |
| macro_q | 0.844746115909091 | 0.021915562500000003 |
| n_low | 464 | 364 |
| n_high | 361 | 461 |
| passing_pairs | 0 | 6 |

- R576 顶层结论：`admitted_for_research`（本审计不改写）

修复后通过的 pair：

- `ext_alt_hs300_cs_spread_60d`
- `ext_alt_hs300_holder_top10_share_chg_qoq`
- `ext_alt_hs300_idio_vol_20d_low`
- `ext_alt_hs300_idio_vol_40d_low`
- `ext_alt_hs300_idio_vol_60d_low`
- `ext_alt_hs300_lhb_inst_net_buy_ratio_20d`

## 逐 pair 对照

| 因子 | 缺陷 ic_diff | 修复 ic_diff | 缺陷 p | 修复 p |
| --- | ---: | ---: | ---: | ---: |
| dividend_yield | 0.014044 | -0.027206 | 0.42057942 | 0.10789211 |
| fund_holding_ratio_low | -0.018537 | -0.010565 | 0.11888112 | 0.4035964 |
| holder_top10_share_chg_qoq | 0.009708 | 0.01803 | 0.10989011 | 0.00599401 |
| holder_top10_share_chg_yoy | -0.000989 | -0.002846 | 0.89410589 | 0.66733267 |
| lhb_event_count_20d_low | 0.014702 | -0.010558 | 0.05294705 | 0.21178821 |
| lhb_inst_net_buy_ratio_20d | 0.010726 | -0.026232 | 0.05594406 | 0.000999 |
| short_ratio_low | 0.010133 | -0.006374 | 0.40559441 | 0.6003996 |
| idio_vol_40d_low | 0.003568 | -0.041136 | 0.80719281 | 0.002997 |
| vol_of_vol_60d_low | 0.000232 | -0.01872 | 0.98601399 | 0.19480519 |
| idio_vol_60d_low | 0.002059 | -0.045465 | 0.89310689 | 0.000999 |
| idio_vol_20d_low | 0.010709 | -0.035087 | 0.39460539 | 0.01198801 |
| cs_spread_60d | -0.013736 | 0.04675 | 0.32467532 | 0.002997 |
| vol_of_vol_20d_low | -0.003582 | -0.011786 | 0.79420579 | 0.37862138 |

## R460

- 条件变量数：8（含该字段：True）
- 单元数：32
- q_value 为 null：32 / 32
- raw_p 为 null：32 / 32
- bootstrap 为 null：32 / 32
- gate 通过：0
- 月内同时含高低态的月份数（缺陷 / 修复）：0 / 0
- 结论：R460 的 bootstrap p 值结构性地不可得（月内状态恒定），因此无论该字段取何值，`gate.pass` 恒为 false。

## Regime 排名

已发布值（2026-11-10 生成，当时指数前向收益尾部更短）：

| 项 | 已发布（缺陷列） |
| --- | ---: |
| 排名 | 31 / 38 |
| tier | inverse_direction |
| 5d beta (n=1301) | -0.012551 |
| 20d beta (n=1286) | -0.00565 |

同口径重建（同一当前指数日期，缺陷 vs 修复）：

| 项 | 缺陷重建 | 修复重建 |
| --- | ---: | ---: |
| 排名 | 32 / 38 | 27 / 38 |
| tier | inverse_direction | watch_conditioner |
| 5d beta (n=1316) | -0.009145 | 0.024576 |
| 5d q | 0.98438087 | 0.86140806 |
| 20d beta (n=1307) | -0.011665 | 0.033235 |
| 20d q | 0.99436765 | 0.99436765 |

- 指数前向收益样本：5d=1316，20d=1307；已发布 n=(1301, 1286)。差额来自指数序列在产物生成后继续更新，不是因子值差异。
- 缺陷 vs 修复的 n 是否一致：True

## R578（唯一 project_formal）

- 顶层结论：`admitted_for_research`
- confirmed pairs：73
- 含 `m1_m2_scissors_chg_1m` 的 pair 数：0
- 结论：该缺陷不触及 R578 的任何 confirmed pair；R578 不因本缺陷失效。

## ext_data 版本

| 版本 | 有值日期 | 最后非空日 |
| --- | ---: | --- |
| v1 | 2150 | 2026-11-13 |
| v2 | 2129 | 2026-10-15 |
| v3 | 2150 | 2026-11-13 |

- 三版本共同有值日期：2129；v1==v2 2129；v1==v3 2129
- 2026-10-16 是否在共同集合内：False

## 需要决策

- R576 content amendment: repairing the field changes macro_summary.m1_m2_scissors_chg_1m.passing_pairs from 0 to 6 pairs. Decide whether to publish an R576 amendment; this audit does not rewrite R576 bytes.
- ext_data rebuild: the repaired column must be published as a new dated ext dataset (v4) before any downstream rerun; v1/v2/v3 bytes stay immutable.
- legacy builder: scripts/_r265_build_alt_factor_data_r131.py carries the same defect and is not ledger-bound; decide whether to freeze or repair it.
- Regime study: the reconstructed tier changes from inverse_direction to watch_conditioner (rank 32 -> 27). Both sides are insignificant and the promising gate is never reached, but decide whether to rerun research_alt_factor_regime.py on a repaired v4 dataset and publish a new dated regime artifact.
- R578: no amendment is required for this defect because the field appears in 0 of 73 confirmed pairs.

## 边界

- 本审计只重建该字段；其他 108 个 ext 字段未改动。
- 本审计不重建 ext_data，不重跑 R576/R460/R578，不修改台账。
- regime 排名使用与 `research_alt_factor_regime.py` 相同的回归与 tier 规则；但其余 37 个因子沿用已发布值。
