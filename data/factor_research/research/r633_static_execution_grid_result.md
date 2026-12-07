# R633 静态 13 因子执行层网格（固定当前 283 成分池）

> `research_type=diagnostic_simulation`；不是 `project_formal`。
> 固定当前成分池（survivorship bias acknowledged，historical PIT claim=false）；评分只用 R630 static_equal 的 13 因子 `core_score` 等权，不碰宏观门控。
> 基线对照：R630 static 默认 p10/rank20/h60，result SHA-256 `76dcd7b462c2ddaa6379b997d69a4d19747f88413d23f17c46a95922cef07c7b`。
> train 2x 按 excess Sharpe 选参，validation 只确认，recent/full 只披露。

## 结论

- 合同结论：`rejected`
- research gate：`rejected_on_fixed_current_universe`
- 选中参数：`p10_rank20_h60` (max_positions=10, top_rank=20, max_hold_days=60)
- 14 条 admission gate：`FAIL`，失败 4 条：['full_beats_static_control', 'recent_beats_static_control', 'validation_beats_static_control', 'validation_excess_noise_floor']

## 网格与 train 选参（2x）

- 请求网格 27 点；实际有效 24 点；无效 3 点为 `max_positions=30 & top_rank=20`（top_rank<max_positions）。

| 参数 | 持仓 | top_rank | 持有 | 年化 | 年化超额 HS300 | excess Sharpe | MDD | 交易 | p | q | 选中 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| p10_rank20_h30 | 10 | 20 | 30 | +19.11% | +19.69% | +1.3191 | -12.99% | 222 | +0.983093 | +1.000000 |  |
| p10_rank20_h60 | 10 | 20 | 60 | +26.06% | +26.62% | +1.6443 | -13.37% | 120 | +1.000000 | +1.000000 | **YES** |
| p10_rank20_h90 | 10 | 20 | 90 | +20.44% | +21.02% | +1.3883 | -10.48% | 83 | +0.946792 | +1.000000 |  |
| p10_rank40_h30 | 10 | 40 | 30 | +9.68% | +10.33% | +0.7360 | -13.37% | 226 | +0.999680 | +1.000000 |  |
| p10_rank40_h60 | 10 | 40 | 60 | +17.60% | +18.20% | +1.1579 | -13.12% | 118 | +0.990875 | +1.000000 |  |
| p10_rank40_h90 | 10 | 40 | 90 | +23.53% | +24.10% | +1.4849 | -10.53% | 87 | +0.717922 | +1.000000 |  |
| p10_rank60_h30 | 10 | 60 | 30 | +9.68% | +10.33% | +0.7360 | -13.37% | 226 | +0.999680 | +1.000000 |  |
| p10_rank60_h60 | 10 | 60 | 60 | +17.60% | +18.20% | +1.1579 | -13.12% | 118 | +0.990875 | +1.000000 |  |
| p10_rank60_h90 | 10 | 60 | 90 | +23.53% | +24.10% | +1.4849 | -10.53% | 87 | +0.717922 | +1.000000 |  |
| p20_rank20_h30 | 20 | 20 | 30 | +17.02% | +17.62% | +1.2214 | -9.61% | 391 | +0.963090 | +1.000000 |  |
| p20_rank20_h60 | 20 | 20 | 60 | +22.56% | +23.13% | +1.5069 | -8.66% | 228 | +0.763388 | +1.000000 |  |
| p20_rank20_h90 | 20 | 20 | 90 | +20.05% | +20.63% | +1.3273 | -9.80% | 164 | +0.891456 | +1.000000 |  |
| p20_rank40_h30 | 20 | 40 | 30 | +19.45% | +20.03% | +1.2667 | -10.52% | 451 | +0.867204 | +1.000000 |  |
| p20_rank40_h60 | 20 | 40 | 60 | +23.03% | +23.59% | +1.4136 | -10.14% | 245 | +0.699284 | +1.000000 |  |
| p20_rank40_h90 | 20 | 40 | 90 | +22.56% | +23.12% | +1.4350 | -9.48% | 173 | +0.723135 | +1.000000 |  |
| p20_rank60_h30 | 20 | 60 | 30 | +18.85% | +19.44% | +1.2373 | -10.61% | 451 | +0.880924 | +1.000000 |  |
| p20_rank60_h60 | 20 | 60 | 60 | +19.31% | +19.89% | +1.2668 | -10.35% | 238 | +0.888912 | +1.000000 |  |
| p20_rank60_h90 | 20 | 60 | 90 | +22.01% | +22.58% | +1.4053 | -9.92% | 174 | +0.765777 | +1.000000 |  |
| p30_rank40_h30 | 30 | 40 | 30 | +19.19% | +19.78% | +1.2882 | -10.86% | 658 | +0.862763 | +1.000000 |  |
| p30_rank40_h60 | 30 | 40 | 60 | +19.68% | +20.26% | +1.2867 | -10.73% | 362 | +0.879286 | +1.000000 |  |
| p30_rank40_h90 | 30 | 40 | 90 | +20.65% | +21.23% | +1.3571 | -9.63% | 268 | +0.824144 | +1.000000 |  |
| p30_rank60_h30 | 30 | 60 | 30 | +20.32% | +20.90% | +1.3271 | -11.56% | 684 | +0.808413 | +1.000000 |  |
| p30_rank60_h60 | 30 | 60 | 60 | +20.82% | +21.40% | +1.3670 | -10.14% | 362 | +0.825992 | +1.000000 |  |
| p30_rank60_h90 | 30 | 60 | 90 | +18.08% | +18.67% | +1.2289 | -10.63% | 266 | +0.893558 | +1.000000 |  |

## BH-FDR（train 超额显著性）

- 方法：`newey_west_lag20_one_sided_positive_then_benjamini_hochberg`；family size `24`；NW lag `20`；默认点 p=1；q<=0.20 仅作为报告口径（不参与选参）。
- 选中点 `p10_rank20_h60`：p=`+1.00000000`，q=`+1.00000000`，p<=0.05=`False`，q<=0.20=`False`。
- q<=0.20 的网格点：无。

## Validation 确认与 full/recent 披露

| 口径 | 成本 | 总收益 | 年化 | 年化超额 HS300 | Sharpe | MDD | 交易 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 选中 validation | 2x | +6.00% | +8.22% | -14.35% | +0.7300 | -6.13% | 40 |
| 选中 validation | 3x | +5.40% | +7.39% | -15.13% | +0.6700 | -6.15% | 40 |
| R630 对照 validation | 2x | +6.00% | +8.22% | -14.35% | +0.7300 | -6.13% | 40 |
| R630 对照 validation | 3x | +5.40% | +7.39% | -15.13% | +0.6700 | -6.15% | 40 |
| 选中 full | 2x | +85.34% | +15.29% | +14.93% | +1.0800 | -16.08% | 196 |
| R630 对照 full | 2x | +85.34% | +15.29% | +14.93% | +1.0800 | -16.08% | 196 |
| 选中 full | 3x | +80.35% | +14.56% | +14.20% | +1.0400 | -16.53% | 196 |
| R630 对照 full | 3x | +80.35% | +14.56% | +14.20% | +1.0400 | -16.53% | 196 |
| 选中 full | 5x | +70.55% | +13.10% | +12.71% | +0.9400 | -17.51% | 196 |
| R630 对照 full | 5x | +70.55% | +13.10% | +12.71% | +0.9400 | -17.51% | 196 |
| 选中 recent | 2x | -2.02% | -1.98% | +7.21% | -0.1000 | -15.49% | 51 |
| R630 对照 recent | 2x | -2.02% | -1.98% | +7.21% | -0.1000 | -15.49% | 51 |
| 选中 recent | 3x | -2.70% | -2.64% | +6.54% | -0.1500 | -15.76% | 51 |
| R630 对照 recent | 3x | -2.70% | -2.64% | +6.54% | -0.1500 | -15.76% | 51 |

## 14 条 admission gate（primary=选中组合，control=R630 static 默认）

| # | check | 实际值 | 阈值 | gap | 判定 |
| ---: | --- | ---: | ---: | --- | --- |
| 1 | downside_capture_max | -1.29100146 | 1.0 | PASS by +2.2910 | PASS |
| 2 | excess_sharpe_min | 1.05465187 | 0.4 | PASS by +0.6547 | PASS |
| 3 | formal_evidence_all_passed | true | True | PASS | PASS |
| 4 | full_beats_static_control | +14.93% vs +14.93% (spread +0.00%) | 0.0 | FAIL by +0.0000 | **FAIL** |
| 5 | full_excess_annual_min | +14.93% | 0.08 | PASS by +0.0693 | PASS |
| 6 | no_leverage_max_exposure | 0.9886 | 1.0 | PASS by +0.0114 | PASS |
| 7 | primary_core_excess | true | True | PASS | PASS |
| 8 | primary_symmetric_capture_diagnostic | true | True | PASS | PASS |
| 9 | recent_beats_static_control | +7.21% vs +7.21% (spread +0.00%) | 0.0 | FAIL by +0.0000 | **FAIL** |
| 10 | recent_excess_annual_positive | +7.21% | 0.0 | PASS by +0.0721 | PASS |
| 11 | stress_3x_excess_annual_min | +14.20% | 0.06 | PASS by +0.0820 | PASS |
| 12 | upside_capture_min_defensive | 1.08978347 | 0.0 | PASS by +1.0898 | PASS |
| 13 | validation_beats_static_control | -14.35% vs -14.35% (spread +0.00%) | 0.0 | FAIL by +0.0000 | **FAIL** |
| 14 | validation_excess_noise_floor | -14.35% | -0.02 | FAIL by -0.1235 | **FAIL** |

## R630 基线同 runner 重算校验

| 窗口 | 成本 | 状态 |
| --- | ---: | --- |
| full | 2x | PASS（逐字段一致） |
| full | 3x | PASS（逐字段一致） |
| full | 5x | PASS（逐字段一致） |
| train | 2x | PASS（逐字段一致） |
| train | 3x | PASS（逐字段一致） |
| validation | 2x | PASS（逐字段一致） |
| validation | 3x | PASS（逐字段一致） |
| recent | 2x | PASS（逐字段一致） |
| recent | 3x | PASS（逐字段一致） |

## 运行与绑定

- run 数：`62`（24 网格点 × 2x/3x = 48；baseline extra 7；selected detail 7）。
- 全部 run 均通过 `run_with_evidence` + `require_formal_evidence`；manifest 路径与 SHA-256 见 result JSON `metrics.run_manifests`。
- 最大平均敞口（全部 run）：`+0.9886`；无杠杆。
- preregistration SHA-256：`7599ea61f96d5d920a6c7de99d7c5c7658bddf8a5f36149ddd3d30bd1f4c376e`。
- R630 result SHA-256：`76dcd7b462c2ddaa6379b997d69a4d19747f88413d23f17c46a95922cef07c7b`；R601 result SHA-256：`950b98a1a2f9bfdb3790de955cb0fd8cafdb1f4ea7647bddfb94c5f4813a81ed`。
- runtime code bundle SHA-256：`e150c5f3f3d7826a88928b950299e77ccc09e556419bcd24d8af01d43f9a13ec`；固定池 symbol SHA-256：`ba99e6335613fd81607f160c28ece5f496cbc77e076380548417e318e34e84b1`。

## 已知限制

- R633 是 diagnostic_simulation：universe_policy=fixed_current_constituents、historical_pit_claim=false；用 2026-12-07 当前 300 成分回溯 2022-2026 历史，存在选池前视偏差，结论不可声称历史 PIT alpha，不可升级 active。
- 固定池严格复用 R630 build_fixed_universe：current_members.json 300 只按 2022-01-05..2024-12-31（725 sessions）kline 覆盖率 >=95% 筛出 283 只；symbol hash 必须为 ba99e6335613fd81607f160c28ece5f496cbc77e076380548417e318e34e84b1。
- 评分严格只用 R630 static_equal 的 core_score（13 因子 rank percentile 等权均值），不读取宏观门控、不使用 conditional score。
- 执行参数网格冻结为 27 个请求点中的 24 个有效点：max_positions ∈ {10,20,30} × top_rank ∈ {20,40,60} × max_hold_days ∈ {30,60,90}；max_positions=30 & top_rank=20 的 3 点因 top_rank<max_positions 无效。
- train 选参只使用 train 2x 的 excess Sharpe，validation/recent/full 不参与选参；BH-FDR 是 train 超额显著性的多重比较诊断，不是选参过滤条件。
- R630 static 默认 p10/rank20/h60 的 baseline 数字按 result SHA-256 76dcd7b462c2ddaa6379b997d69a4d19747f88413d23f17c46a95922cef07c7b 引用；同 runner 内重算的 baseline 必须逐字段一致，否则 fail。
- 14 条 admission gate 原样照抄 R578/R630 语义（15 个 gate 字段）；任何一条失败即 rejected，不得事后放宽。
- 所有 62 个 run 走项目 engine 的 run_with_evidence + require_formal_evidence；formal_evidence 仅用于诊断证据，不是 project_formal 准入声明。
- Kline 数据截止 2026-11-05；本地目录可能含 2026-11-05 之后的全市场快照分区，完整树哈希用于字节冻结，但所有窗口、收益与指标只使用 <=2026-11-05 的数据。
- 行业历史来自 r526 industry_history 的重建 proxy，不是严格发布时点 vintage；industry_cap=3 的约束对行业分类修订敏感。
- R633 不是 forward OOS、shadow 或 paper 证据；固定当前成分池历史结果不构成 active、订单或生产准入。
- R630/R601 已发布文件字节保持不变；R633 只新增证据，不修改旧 admission 或旧结论。
- 5x 成本是压力诊断，不是硬否决；3x full >= 6% 是硬 gate，无杠杆且最大平均敞口 <= 100%。

## 负知识

- primary full_beats_static_control: +14.93% vs +14.93% (spread +0.00%); threshold 0.0; FAIL by +0.0000
- primary recent_beats_static_control: +7.21% vs +7.21% (spread +0.00%); threshold 0.0; FAIL by +0.0000
- primary validation_beats_static_control: -14.35% vs -14.35% (spread +0.00%); threshold 0.0; FAIL by +0.0000
- primary validation_excess_noise_floor: -14.35%; threshold -0.02; FAIL by -0.1235
