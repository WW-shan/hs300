# R624A R578 止损/退出规则网格（R624 修订）

> research_type=`diagnostic_simulation`；纯历史 PIT 至 2026-11-05；不是 `project_formal` 证据。
> score 直接调用 R578.build_score_panel；其余固定 max_positions=10、industry_cap=3、max_hold_days=60、equal sizing。

## 结论

- 合同结论：`rejected`
- research gate：`rejected`
- 最终准入上限：`diagnostic_only`
- 实际 run：45 = 2x 36 + 3x 9
- 无候选通过全部 8 条 gate。
- 报告结论：**止损 -12%/无 trailing 未被超越**

## Baseline 一致性

- canonical score SHA-256：`563babda1e1120ac6f4fad7b194ea90ca6e45f7f2e2b91cc86418ae47161ce63`
- max abs diff vs R578 score：0.000000000000 (容差 1e-10)
- R578 coverage 一致：是
- R578 validation/recent 年化超额、R601 train 默认点交叉检查见结果 JSON 的 `baseline_consistency`。

## BH family

- family size：11（baseline 不计入）
- family：sl_neg0p08_tr_none, sl_neg0p08_tr_neg0p10, sl_neg0p08_tr_neg0p15, sl_neg0p12_tr_neg0p10, sl_neg0p12_tr_neg0p15, sl_neg0p16_tr_none, sl_neg0p16_tr_neg0p10, sl_neg0p16_tr_neg0p15, sl_none_tr_none, sl_none_tr_neg0p10, sl_none_tr_neg0p15

## Train 2x

| point | stop | trailing | excess HS300 | MDD | Sharpe | trades | Δexcess vs baseline | NW20 p⁺ | NW20 p² | corr |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| sl_neg0p08_tr_none | -8.00% | — | 20.86% | -12.90% | 1.1900 | 143 | -2.34% | 0.7418 | 0.5163 | 0.9664 |
| sl_neg0p08_tr_neg0p10 | -8.00% | -10.00% | 18.66% | -12.83% | 1.1000 | 172 | -4.54% | 0.8343 | 0.3313 | 0.9493 |
| sl_neg0p08_tr_neg0p15 | -8.00% | -15.00% | 19.27% | -13.95% | 1.1200 | 149 | -3.92% | 0.8007 | 0.3986 | 0.9562 |
| sl_neg0p12_tr_none | -12.00% | — | 23.20% | -15.08% | 1.3500 | 128 | 0.00% | 1 | 1 | 1.0000 |
| sl_neg0p12_tr_neg0p10 | -12.00% | -10.00% | 16.21% | -13.08% | 0.9700 | 167 | -6.98% | 0.9515 | 0.09694 | 0.9531 |
| sl_neg0p12_tr_neg0p15 | -12.00% | -15.00% | 19.32% | -13.72% | 1.1200 | 135 | -3.87% | 0.8654 | 0.2692 | 0.9606 |
| sl_neg0p16_tr_none | -16.00% | — | 23.90% | -11.79% | 1.3800 | 122 | 0.70% | 0.426 | 0.852 | 0.9553 |
| sl_neg0p16_tr_neg0p10 | -16.00% | -10.00% | 16.21% | -13.08% | 0.9700 | 167 | -6.98% | 0.9515 | 0.09694 | 0.9531 |
| sl_neg0p16_tr_neg0p15 | -16.00% | -15.00% | 22.36% | -14.32% | 1.3100 | 129 | -0.83% | 0.5858 | 0.8284 | 0.9650 |
| sl_none_tr_none | — | — | 18.61% | -10.18% | 1.1300 | 121 | -4.58% | 0.9042 | 0.1916 | 0.9624 |
| sl_none_tr_neg0p10 | — | -10.00% | 16.21% | -13.08% | 0.9700 | 167 | -6.98% | 0.9515 | 0.09694 | 0.9531 |
| sl_none_tr_neg0p15 | — | -15.00% | 22.36% | -14.32% | 1.3100 | 129 | -0.83% | 0.5858 | 0.8284 | 0.9650 |

## Validation 2x

| point | stop | trailing | excess HS300 | MDD | Sharpe | trades | Δexcess vs baseline | NW20 p⁺ | NW20 p² | corr |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| sl_neg0p08_tr_none | -8.00% | — | -13.47% | -7.72% | 0.7500 | 47 | -7.38% | 0.9372 | 0.1256 | 0.9652 |
| sl_neg0p08_tr_neg0p10 | -8.00% | -10.00% | -15.89% | -6.85% | 0.5900 | 46 | -9.80% | 0.986 | 0.0281 | 0.9596 |
| sl_neg0p08_tr_neg0p15 | -8.00% | -15.00% | -13.83% | -7.69% | 0.7200 | 47 | -7.74% | 0.9494 | 0.1012 | 0.9653 |
| sl_neg0p12_tr_none | -12.00% | — | -6.09% | -5.50% | 1.4200 | 41 | 0.00% | 1 | 1 | 1.0000 |
| sl_neg0p12_tr_neg0p10 | -12.00% | -10.00% | -12.32% | -6.04% | 0.8800 | 44 | -6.23% | 0.9791 | 0.0417 | 0.9604 |
| sl_neg0p12_tr_neg0p15 | -12.00% | -15.00% | -7.68% | -6.15% | 1.2200 | 43 | -1.59% | 0.7986 | 0.4029 | 0.9882 |
| sl_neg0p16_tr_none | -16.00% | — | -6.09% | -5.50% | 1.4200 | 41 | 0.00% | 1 | 1 | 1.0000 |
| sl_neg0p16_tr_neg0p10 | -16.00% | -10.00% | -12.32% | -6.04% | 0.8800 | 44 | -6.23% | 0.9791 | 0.0417 | 0.9604 |
| sl_neg0p16_tr_neg0p15 | -16.00% | -15.00% | -7.68% | -6.15% | 1.2200 | 43 | -1.59% | 0.7986 | 0.4029 | 0.9882 |
| sl_none_tr_none | — | — | -6.09% | -5.50% | 1.4200 | 41 | 0.00% | 1 | 1 | 1.0000 |
| sl_none_tr_neg0p10 | — | -10.00% | -12.32% | -6.04% | 0.8800 | 44 | -6.23% | 0.9791 | 0.0417 | 0.9604 |
| sl_none_tr_neg0p15 | — | -15.00% | -7.68% | -6.15% | 1.2200 | 43 | -1.59% | 0.7986 | 0.4029 | 0.9882 |

## Recent 2x

| point | stop | trailing | excess HS300 | MDD | Sharpe | trades | Δexcess vs baseline | NW20 p⁺ | NW20 p² | corr |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| sl_neg0p08_tr_none | -8.00% | — | 0.57% | -19.30% | -0.7300 | 62 | -2.02% | 0.7557 | 0.4886 | 0.9352 |
| sl_neg0p08_tr_neg0p10 | -8.00% | -10.00% | 4.20% | -16.86% | -0.3700 | 63 | 1.60% | 0.3129 | 0.6258 | 0.9230 |
| sl_neg0p08_tr_neg0p15 | -8.00% | -15.00% | 4.27% | -17.89% | -0.3800 | 65 | 1.68% | 0.3131 | 0.6261 | 0.9328 |
| sl_neg0p12_tr_none | -12.00% | — | 2.59% | -18.50% | -0.5300 | 52 | 0.00% | 1 | 1 | 1.0000 |
| sl_neg0p12_tr_neg0p10 | -12.00% | -10.00% | 5.30% | -15.81% | -0.2800 | 62 | 2.70% | 0.1702 | 0.3404 | 0.9312 |
| sl_neg0p12_tr_neg0p15 | -12.00% | -15.00% | 1.36% | -19.50% | -0.6500 | 52 | -1.23% | 0.8281 | 0.3438 | 0.9908 |
| sl_neg0p16_tr_none | -16.00% | — | 6.66% | -17.52% | -0.1500 | 54 | 4.07% | 0.1528 | 0.3057 | 0.9620 |
| sl_neg0p16_tr_neg0p10 | -16.00% | -10.00% | 5.30% | -15.81% | -0.2800 | 62 | 2.70% | 0.1702 | 0.3404 | 0.9312 |
| sl_neg0p16_tr_neg0p15 | -16.00% | -15.00% | 0.19% | -21.24% | -0.7300 | 56 | -2.40% | 0.7851 | 0.4298 | 0.9657 |
| sl_none_tr_none | — | — | 3.15% | -20.38% | -0.4300 | 51 | 0.56% | 0.4371 | 0.8741 | 0.9534 |
| sl_none_tr_neg0p10 | — | -10.00% | 5.30% | -15.81% | -0.2800 | 62 | 2.70% | 0.1702 | 0.3404 | 0.9312 |
| sl_none_tr_neg0p15 | — | -15.00% | 0.19% | -21.24% | -0.7300 | 56 | -2.40% | 0.7851 | 0.4298 | 0.9657 |

## 3x 压力（baseline + train 最优 2 个非默认点）

### sl_neg0p12_tr_none — stop_loss=-12.00%, trailing_stop=—

| window | excess HS300 | MDD | Sharpe | trades | Δexcess vs baseline 3x | NW20 p⁺ | NW20 p² | corr |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| train | 22.44% | -15.30% | 1.3100 | 128 | 0.00% | 1 | 1 | 1.0000 |
| validation | -6.91% | -5.62% | 1.3500 | 41 | 0.00% | 1 | 1 | 1.0000 |
| recent | 2.01% | -18.76% | -0.5800 | 52 | 0.00% | 1 | 1 | 1.0000 |

### sl_neg0p16_tr_none — stop_loss=-16.00%, trailing_stop=—

| window | excess HS300 | MDD | Sharpe | trades | Δexcess vs baseline 3x | NW20 p⁺ | NW20 p² | corr |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| train | 23.15% | -12.01% | 1.3400 | 122 | 0.71% | 0.4247 | 0.8493 | 0.9553 |
| validation | -6.91% | -5.62% | 1.3500 | 41 | 0.00% | 1 | 1 | 1.0000 |
| recent | 5.91% | -17.76% | -0.2100 | 54 | 3.90% | 0.1591 | 0.3181 | 0.9623 |

### sl_neg0p16_tr_neg0p15 — stop_loss=-16.00%, trailing_stop=-15.00%

| window | excess HS300 | MDD | Sharpe | trades | Δexcess vs baseline 3x | NW20 p⁺ | NW20 p² | corr |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| train | 21.52% | -14.59% | 1.2700 | 129 | -0.91% | 0.5934 | 0.8132 | 0.9645 |
| validation | -8.63% | -6.28% | 1.1500 | 43 | -1.72% | 0.82 | 0.36 | 0.9879 |
| recent | -0.48% | -21.56% | -0.7900 | 56 | -2.49% | 0.7961 | 0.4077 | 0.9659 |

## 8 条预注册 gate 逐条

| point | train Δ>0 | train p⁺≤0.05 | BH q≤0.20 | val≥base-0.5pp | recent≥base-0.5pp | beta<0显著 | 3x train Δ≥0 | train MDD≥base-1pp | candidate |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| sl_neg0p08_tr_none | 未过 | 未过 | 未过 | 未过 | 未过 | 通过 | not_evaluated | 通过 | 否 |
| sl_neg0p08_tr_neg0p10 | 未过 | 未过 | 未过 | 未过 | 通过 | 通过 | not_evaluated | 通过 | 否 |
| sl_neg0p08_tr_neg0p15 | 未过 | 未过 | 未过 | 未过 | 通过 | 通过 | not_evaluated | 通过 | 否 |
| sl_neg0p12_tr_none | — | — | — | — | — | — | — | — | 否 |
| sl_neg0p12_tr_neg0p10 | 未过 | 未过 | 未过 | 未过 | 通过 | 通过 | not_evaluated | 通过 | 否 |
| sl_neg0p12_tr_neg0p15 | 未过 | 未过 | 未过 | 未过 | 未过 | 通过 | not_evaluated | 通过 | 否 |
| sl_neg0p16_tr_none | 通过 | 未过 | 未过 | 通过 | 通过 | 通过 | 通过 | 通过 | 否 |
| sl_neg0p16_tr_neg0p10 | 未过 | 未过 | 未过 | 未过 | 通过 | 通过 | not_evaluated | 通过 | 否 |
| sl_neg0p16_tr_neg0p15 | 未过 | 未过 | 未过 | 未过 | 未过 | 通过 | 未过 | 通过 | 否 |
| sl_none_tr_none | 未过 | 未过 | 未过 | 通过 | 通过 | 通过 | not_evaluated | 通过 | 否 |
| sl_none_tr_neg0p10 | 未过 | 未过 | 未过 | 未过 | 通过 | 通过 | not_evaluated | 通过 | 否 |
| sl_none_tr_neg0p15 | 未过 | 未过 | 未过 | 未过 | 未过 | 通过 | not_evaluated | 通过 | 否 |

## 统计说明

- NW lag=20；单侧正向 p 与双侧 p 均来自同一 HAC t 统计量；corr 为同日策略收益 Pearson 相关。
- validation/recent 仅作 `baseline - 0.005` 非劣下界，**不设改善上限**；显著改善仍可通过。
- beta 为日超额（策略日收益减 HS300 日收益）对 HS300 日收益的 NW20 HAC OLS；pooled 拼接三个独立窗口，仅作近似复核。

## Known limits

- R624A 是 diagnostic_simulation，不是 project_formal 证据，不是策略准入、交易建议或可生产策略。
- 即使 primary 通过全部 8 条预注册 gate，它也只是同一段历史样本上的止损/退出网格最优，不是独立 OOS；不得据此升级 active/生产或生成执行输出。
- 探索性网格用 BH 控多重比较；validation/recent 仅作非劣下界，不设改善上限（R622 曾误要求 p>0.20 不可区分导致显著改善被判失败，R623 已纠正，本轮沿用正确设计）。
- BH family 是实际非默认网格点数 11；baseline(-0.12,None) 不进入 BH family，避免把默认点自身作为多重比较检验。
- validation/recent 只确认 primary 的非劣下界 baseline-0.005；显著改善仍可通过，绝不作为选参输入。
- 防御性 beta 使用 train/validation/recent 三个独立 2x 窗口的日超额收益与 HS300 日收益拼接后做 NW20 HAC OLS；拼接不是一条连续权益曲线，仅作近似复核。
- 3x 压力只对 baseline 与训练期年化超额最高的 2 个非默认点执行；未跑 3x 的候选 gate 7 记为 not_evaluated，不能成为 primary。
- 73 对来自 R577A 在同一历史因子与宏观样本上的确认结果，不是独立 OOS；HS300 成分和行业历史是重建代理，存在幸存者偏差与重建偏差。
- trailing_stop 按项目引擎语义传入负的比例值，引擎以绝对值归一化到 [0.005,0.5]；stop_loss=None 与 trailing_stop=None 分别表示禁用对应退出。
- R578 的 null-as-zero 投票、完整 factor-pair 分母、rank percentile、FACTOR_DIRECTIONS 与 fallback 全 13 因子等权均保持不变；本轮只改变 stop_loss/trailing_stop。
- 主网格为 12 点 x 3 窗口 x 2x，共 36 run；3x 压力为 baseline + train 最优 2 个非默认点 x 3 窗口，共 9 run；总计 45 run。未报告 5x、容量、冲击成本或流动性结论。
- R624 attempt1 在结果发布前失败，原因是把本轮 score 一致性错误扩展为必须复现旧 R578/R601 发布回测数值；R624A 保留 R624 失败证据，只把预注册要求的 R578 score 逐值一致性作为硬 gate，旧回测数值差异仅披露。
- 2026-11-05 为冻结 PIT 终点；不进行前向采集、同步、定时任务、网络抓取或生产输出。

## 产物

- result：``
- markdown：``
- ledger record：``
