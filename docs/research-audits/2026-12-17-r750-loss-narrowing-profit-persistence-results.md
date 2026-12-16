# R750 亏损收窄与三季度盈利持续性结果

R750 已发布至 ResearchLedger #441，类型为 `diagnostic_simulation`，结论为 `diagnostic_only`。按[冻结方案](2026-12-17-r750-loss-narrowing-profit-persistence-plan.md)在 R714 当前对照上运行 36 条正式路径（三个臂、2x/3x/5x 成本与七个窗口），全部通过 `run_with_evidence`、证据 guard、manifest/SHA 与运行时绑定；没有 IC 网格、联网采集、定时任务、组合激活或订单。冻结 283 股、历史截止 2026-11-05，`active_version=null`。

## 训练选择与验证

| 候选 | 训练平均年化超额差 | 三折复合收益差 | 训练资格 | 验证状态 |
| --- | ---: | ---: | --- | --- |
| B5 亏损收窄 | +0.0000pp | +0.0000pp | 否（两项不严格为正） | 未进入确认 |
| B6 三季度盈利持续性 | +0.0529pp | +0.1849pp | 是 | 验证未确认 |

B6 仅在 f3 产生训练差异（年化超额 +0.1587pp），f1、f2 与对照相同；训练入选只说明按冻结选择规则进入验证，不等于有效。B6 的 validation 2x 年化超额为 −15.2557%，与对照相同，增量为 0，未达到“候选绝对超额与相对增量均严格为正”的确认条件。B5 因训练两项增量均为零，未进入验证确认；不能把零增量解释为因子已经失效。两候选均未获得历史确认。

## 成本后收益与风险披露

下表为 2x 主要窗口；3x 与 5x 仅作成本压力披露，不能用于回选。

| 组合 | 窗口 | 年化收益 | 年化超额 | 最大回撤 | Sharpe | 盈亏比 | 利润因子 | 交易数 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| R714 对照 | train | 30.07% | 30.61% | −11.12% | 1.78 | 2.46 | 4.49 | 117 |
| B5 | train | 30.26% | 30.79% | −11.12% | 1.78 | 2.45 | 4.45 | 117 |
| B6 | train | 29.82% | 30.36% | −11.12% | 1.77 | 2.44 | 4.47 | 117 |
| R714 对照 | validation | 12.11% | −15.26% | −6.52% | 0.99 | 1.72 | 1.86 | 40 |
| B5 | validation | 12.11% | −15.26% | −6.52% | 0.99 | 1.72 | 1.86 | 40 |
| B6 | validation | 12.11% | −15.26% | −6.52% | 0.99 | 1.72 | 1.86 | 40 |
| R714 对照 | full | 19.11% | 18.79% | −15.59% | 1.28 | 1.89 | 2.62 | 195 |
| B5 | full | 19.27% | 18.96% | −15.44% | 1.29 | 1.89 | 2.62 | 195 |
| B6 | full | 18.99% | 18.67% | −15.56% | 1.27 | 1.88 | 2.61 | 195 |

B6 的 full 2x 年化收益比对照低 0.12pp，recent 2x 年化 −2.28%（对照 −2.00%）；因此训练上的小幅增量没有在验证或全期转化为收益改善。B5 的 full 2x 年化高 0.16pp、回撤浅 0.15pp，但训练折无增量，只能作为后续复核线索，不能据此调权或晋级。B5/B6 的 full 3x 分别为 18.58%/18.23%，full 5x 为 17.06%/16.75%；成本压力下均未优于对照（3x 对照 18.35%，5x 对照 16.92%）。

对照 12 条路径的净值曲线哈希、交易哈希和画像与 R714 冻结结果逐条一致；完整 36 条画像在结果 JSON。换手率、回撤恢复、最长连续亏损、收益集中度和仓位/现金利用率未从本次冻结证据中完整拆解，不填零，也不作为淘汰条件。

## 标准验证与证据

固定候选标准验证按真实冻结权益曲线执行 moving-block bootstrap（block size 20、2,000 条路径，B5 全窗口 seed 1505、B6 全窗口 seed 1506）；B6 full 2x 年化 p05/p50/p95 为 7.55%/18.49%/33.40%，prob_positive 0.9975，仅为条件历史重采样，不是配对显著性检验或独立样本外证明。标准验证回执、三张 PNG 及 sidecar 已写入 ResearchLedger #441。

候选定义在冻结预注册与结果 JSON 中保留，未加入观察评分集、未修改研究集 v4 或 `active_version`；B5/B6 与核心现金质量可能重复暴露，本轮未把它包装成独立分散化因子。B5 覆盖稀疏、B6 与其共用营业利润/资产字段，财务日期为最后修订快照的重建代理，仍有幸存者偏差和重复使用验证期限制。B6 训练入选但验证未确认，B5 未入选；两项均保留为历史负知识/后续复核线索，不追加同轴参数网格。

## 证据

- [预注册方案](../../data/factor_research/research/r750_loss_narrowing_profit_persistence_preregistration.json)与[输入/执行绑定](../../data/factor_research/research/r750_loss_narrowing_profit_persistence_preregistration.json)。
- [结果 JSON](../../data/factor_research/research/r750_loss_narrowing_profit_persistence_result.json)与[结果 Markdown](../../data/factor_research/research/r750_loss_narrowing_profit_persistence_result.md)。
- 标准验证附件：`r750_loss_narrowing_profit_persistence_parameter_paths.png`、`r750_loss_narrowing_profit_persistence_parameter_pareto.png`、`r750_loss_narrowing_profit_persistence_parameter_bootstrap.png`。
