# R753 核心因子权重结构结果

R753 已发布至 ResearchLedger #444，类型为 `diagnostic_simulation`，结论为 `diagnostic_only`。按[冻结方案](2026-12-17-r753-core-weight-structure-plan.md)比较 R714 等权基准与两个由 R715 训练三折贡献固定的小幅权重结构，共 36 条正式路径；全部经共享 `run_with_evidence`、证据 guard、manifest/SHA 与运行时绑定。未联网、未定时、未激活组合或生成订单，`active_version=null`。

## 固定权重与结果

基准为 13 项核心等权，现金质量对加权核心残差化权重 0.25。`two_train_positive_high` 将 R715 训练平均剔除差最负的两项核心（股东持股同比、60 日低波动率波动）各从 1.0 提高到 1.10；`holder_qoq_low_only` 将 R715 训练平均剔除差为正的股东持股环比从 1.0 降低到 0.80。两方案均不按 validation、recent 或 full 回选。

| 方案 | 窗口 | 年化收益 | 年化超额 | 最大回撤 | Sharpe | 交易数 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| R714 基准 | train | 30.07% | 30.61% | −11.12% | 1.78 | 117 |
| 两项训练正贡献增权 | train | 24.92% | 25.47% | −13.38% | 1.52 | 118 |
| 股东环比降权 | train | 27.83% | 28.37% | −11.71% | 1.66 | 118 |
| R714 基准 | validation | 12.11% | −15.26% | −6.52% | 0.99 | 40 |
| 两项训练正贡献增权 | validation | 13.06% | −14.37% | −6.52% | 1.05 | 40 |
| 股东环比降权 | validation | 9.28% | −17.90% | −6.28% | 0.81 | 40 |
| R714 基准 | full | 19.11% | 18.79% | −15.59% | 1.28 | 195 |
| 两项训练正贡献增权 | full | 14.94% | 14.58% | −18.19% | 1.04 | 197 |
| 股东环比降权 | full | 18.47% | 18.15% | −12.36% | 1.24 | 195 |

两项训练正贡献增权方案在 train 和 full 均明显弱于基准，且回撤加深；validation 小幅改善但未抵消训练和全期损失。股东环比降权方案在 full 的 2x 年化少 0.63pp、回撤收窄 3.23pp，但 train 年化少 2.25pp、validation 年化少 2.83pp；recent 也弱于基准。全期 3x/5x 的成本压力结果与 2x 方向一致，均保留在结果 JSON。没有证据支持任一方案直接替代 R714 等权对照；两方案保留为风险—收益线索和负知识，不调权、不删除因子、不追加权重网格。



> 文字勘误（附加说明，不改冻结结果）：冻结结果 JSON/Markdown 的 `known_limits` 第三条把增减权方向写反了。实际方案以冻结预注册 `parameters.candidate_binding` 和运行器权重表为准：`two_train_positive_high` 提高训练平均剔除差最负的两项到 1.10，`holder_qoq_low_only` 降低训练平均剔除差为正的一项到 0.80；数值和权重未改变。

## 风险与限制

股东持股同比与环比同属股东结构机制，增权方案增加了该机制集中度；因此“训练贡献高”不自动等于独立信息，不能把本轮的相对权重结果解释成孤立因果效应。固定 283 股和 2026-11-05 截止存在幸存者偏差；财务为最后修订快照，验证期已反复使用，不能声称独立样本外。基准 12 条路径与 R714 冻结结果一致，完整 36 条画像、标准验证回执和交易差额 CSV 已写入台账 #444。

## 证据

- [预注册方案](../../data/factor_research/research/r753_core_weight_structure_preregistration.json)。
- [结果 JSON](../../data/factor_research/research/r753_core_weight_structure_result.json)与[结果 Markdown](../../data/factor_research/research/r753_core_weight_structure_result.md)。
- [逐笔差异 CSV](../../data/factor_research/research/r753_core_weight_structure_trade_changes.csv)。
