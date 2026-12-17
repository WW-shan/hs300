# R759 内置波动目标仓位策略结果

R759 已发布至 ResearchLedger `lr_0c55e7dae714947be952d3a2`，类型为 `diagnostic_simulation`，结论为 `diagnostic_only`。按[冻结方案](2026-12-17-r759-vol-target-policy-plan.md)在 R714 `static13_cq` 当前对照上运行 24 条正式路径；全部经过共享 `run_with_evidence`、证据 guard、manifest/SHA、运行时绑定和对照分数核对。没有联网采集、定时任务、组合激活、订单、杠杆或做空；固定 283 股、历史截止 2026-11-05，`active_version=null`。

## 定义与执行差异

候选评分与 R714 逐值相同，唯一差异是执行层使用内置 `up_vol_target_14`：60 日组合波动目标 14%、最低预算 50%，只缩买入预算、不放大。对照臂保持等权、最大暴露 1.0。评分一致性和 policy 精确绑定均在设计检查与结果诊断中验证。

## 训练选择与验证

训练三折 2x 平均增量年化超额为 −1.3977 个百分点，复合收益差为 −4.4472%；训练未入选，未进入 validation 确认程序。分折增量年化超额为 f1 −1.8152pp、f2 0、f3 −2.3779pp；f2 无变化使平均增量 Sharpe 不可识别。

| 组合 | 窗口 | 年化收益 | 年化超额 | 最大回撤 | Sharpe | 盈亏比 | 利润因子 | 交易数 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| R714 对照 | full | 19.11% | 18.79% | −15.59% | 1.28 | 1.89 | 2.62 | 195 |
| R759 候选 | full | 16.46% | 16.11% | −14.27% | 1.27 | 1.89 | 2.59 | 195 |
| R714 对照 | validation | 12.11% | −15.26% | −6.52% | 0.99 | 1.72 | 1.86 | 40 |
| R759 候选 | validation | 8.46% | −18.66% | −6.52% | 0.75 | 1.72 | 1.61 | 40 |

候选 full 2x 年化比对照低 2.65pp，最大回撤浅 1.32pp；收益下降大于回撤改善，validation 也明显落后。该策略保留为执行层负知识，不调 target、lookback、floor、状态或权重网格。

## 标准验证与限制

固定候选标准验证采用 `standard_validation v1`：GBM 不适用、参数 MC `fixed_frozen`；因训练未入选，bootstrap 状态为 `not_run_as_confirmation`。完整 24 条画像、选择协议和标准验证回执在结果 JSON。

vol target 只缩买入预算，已有持仓仍走原退出路径；它不改变个股排序、止损、持有期或行业上限。固定当前 283 股存在幸存者偏差，验证期和近期已被历史研究反复使用。观察集 v4 和 active 版本不变。

## 证据

- [冻结方案](2026-12-17-r759-vol-target-policy-plan.md)。
- [v1 预注册](../../data/factor_research/research/r759_vol_target_policy_preregistration.json)。
- [v2 预注册](../../data/factor_research/research/r759_vol_target_policy_v2_preregistration.json)。
- [结果 JSON](../../data/factor_research/research/r759_vol_target_policy_v2_result.json)与[结果 Markdown](../../data/factor_research/research/r759_vol_target_policy_v2_result.md)。
