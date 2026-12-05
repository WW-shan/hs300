# R585 — m1−m2 修复后 6 对新区块置换复测

> 本项目研究合同类型为 `statistical_screen`；项目一致性分类为 `diagnostic_statistical_screen`，与 R577 一致。
> 仅评估未来 `confirmed pairs` 候选，不修改 R577A 的 73 对，也不修改 R578。

## 结论

- 输入 pair：6
- 通过 gate：6
- 拒绝：0
- 建议状态：`eligible_as_confirmed_pair_candidates_only`
- 这只是候选资格证据，不是组合收益、交易结果或 R577A/R578 更新。

## 6 对完整结果

| 因子 | IC low | IC high | IC diff | primary p | p20 | p60 | pair q | macro q | direction | gate |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |
| `ext_alt_hs300_cs_spread_60d` | -0.074950 | -0.028200 | +0.046750 | 0.05094905 | 0.11688312 | 0.12187812 | 0.11268731 | 0.10189812 | `high_state_better` / true | **PASS** |
| `ext_alt_hs300_holder_top10_share_chg_qoq` | -0.006498 | +0.011532 | +0.018030 | 0.08891109 | 0.12487512 | 0.16983017 | 0.11268731 | 0.10189812 | `high_state_better` / true | **PASS** |
| `ext_alt_hs300_idio_vol_20d_low` | +0.069949 | +0.034862 | -0.035087 | 0.12787213 | 0.20779221 | 0.24775225 | 0.12787213 | 0.10189812 | `low_state_better` / true | **PASS** |
| `ext_alt_hs300_idio_vol_40d_low` | +0.077695 | +0.036559 | -0.041136 | 0.09390609 | 0.15784216 | 0.19080919 | 0.11268731 | 0.10189812 | `low_state_better` / true | **PASS** |
| `ext_alt_hs300_idio_vol_60d_low` | +0.075396 | +0.029931 | -0.045465 | 0.07392607 | 0.16583417 | 0.17882118 | 0.11268731 | 0.10189812 | `low_state_better` / true | **PASS** |
| `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | +0.016090 | -0.010143 | -0.026232 | 0.01698302 | 0.01998002 | 0.04195804 | 0.10189812 | 0.10189812 | `low_state_better` / true | **PASS** |

状态样本：

| 因子 | n dates | n low | n high | coverage gate | gate reasons |
| --- | ---: | ---: | ---: | --- | --- |
| `ext_alt_hs300_cs_spread_60d` | 825 | 364 | 461 | true | `none` |
| `ext_alt_hs300_holder_top10_share_chg_qoq` | 825 | 364 | 461 | true | `none` |
| `ext_alt_hs300_idio_vol_20d_low` | 825 | 364 | 461 | true | `none` |
| `ext_alt_hs300_idio_vol_40d_low` | 825 | 364 | 461 | true | `none` |
| `ext_alt_hs300_idio_vol_60d_low` | 825 | 364 | 461 | true | `none` |
| `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | 823 | 364 | 459 | true | `none` |

## 宏观层

- macro：`m1_m2_scissors_chg_1m`
- threshold：-0.3
- 本轮重算 macro p：0.10189812
- 本轮 macro q：0.10189812
- R582 v3/iid 参考 macro p/q：0.01298700 / 0.02191556
- `macro_p=min(1, 6×min(6 个 primary block p))`；本轮只检验 1 个 macro，因此 BH 后 `macro_q=macro_p`。

## 与 R581-LA repaired permutation 对照

| 因子 | R581-LA IC diff | R585 IC diff | R581-LA p | R585 block p | p 比值 |
| --- | ---: | ---: | ---: | ---: | ---: |
| `ext_alt_hs300_cs_spread_60d` | +0.046750 | +0.046750 | 0.00299700 | 0.05094905 | 17.000× |
| `ext_alt_hs300_holder_top10_share_chg_qoq` | +0.018030 | +0.018030 | 0.00599401 | 0.08891109 | 14.833× |
| `ext_alt_hs300_idio_vol_20d_low` | -0.035087 | -0.035087 | 0.01198801 | 0.12787213 | 10.667× |
| `ext_alt_hs300_idio_vol_40d_low` | -0.041136 | -0.041136 | 0.00299700 | 0.09390609 | 31.333× |
| `ext_alt_hs300_idio_vol_60d_low` | -0.045465 | -0.045465 | 0.00099900 | 0.07392607 | 74.000× |
| `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | -0.026232 | -0.026232 | 0.00099900 | 0.01698302 | 17.000× |

解释：R581-LA 使用独立标签置换；R585 使用 R577 的连续区块置换。p 值差异主要是检验方法差异，不是同一 p 值的 v3/v4 漂移。

## v4 与 v3 的选择窗数据对照（诊断）

- 选择窗：2022-05-05 至 2025-10-13
- 比较行数：383265
- 6 列在选择窗内是否完全一致：true

| 因子 | null mismatch | value mismatch | max abs diff |
| --- | ---: | ---: | ---: |
| `ext_alt_hs300_cs_spread_60d` | 0 | 0 | 0.000000000000 |
| `ext_alt_hs300_holder_top10_share_chg_qoq` | 0 | 0 | 0.000000000000 |
| `ext_alt_hs300_idio_vol_20d_low` | 0 | 0 | 0.000000000000 |
| `ext_alt_hs300_idio_vol_40d_low` | 0 | 0 | 0.000000000000 |
| `ext_alt_hs300_idio_vol_60d_low` | 0 | 0 | 0.000000000000 |
| `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | 0 | 0 | 0.000000000000 |

v4 的修复差异在本轮 6 列的 train+validation 选择窗内未出现；选择窗外存在少量 recent 差异，但近期数据不参与本任务选择。

## 边界与已知局限

- R585 tests only the six repaired m1_m2 pairs selected after the R582 look-ahead amendment; selection bias is inherited.
- R577A's 73 confirmed pairs and R578 are not modified; R585 outputs are candidate pairs only.
- R581-LA used independent-label permutation on v3, while R585 uses R577 contiguous-block permutation on v4; permutation p-values are not interchangeable.
- The repaired m1_m2 macro threshold is -0.3; high/low state labels remain persistent and only state blocks are shuffled.
- Block sizes 20 and 60 are diagnostic disclosure only and never participate in the gate.
- In the train+validation selection window, the six v3 and v4 factor series compared here are identical; observed v4 changes outside that window cannot affect R585.
- R582's iid macro_q was an across-macro BH value; R585's macro_q is over one macro and therefore equals its macro_p.
- No recent diagnostics are used for selection, and no portfolio return, order, leverage, active version, or production output is produced.

## 负知识

- 本轮 6 对均通过 gate，无拒绝对。
