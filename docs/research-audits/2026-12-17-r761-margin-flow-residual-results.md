# R761 低融资买盘核心残差结果

R761 已发布至 ResearchLedger `lr_c89f641428212c4b74183bc1`，类型为 `diagnostic_simulation`，结论为 `diagnostic_only`。按[冻结方案](2026-12-17-r761-margin-flow-residual-plan.md)在 R714 `static13_cq` 当前对照上运行 24 条正式路径；全部经过共享 `run_with_evidence`、证据 guard、manifest/SHA、运行时绑定和对照分数核对。没有联网采集、定时任务、组合激活、订单、杠杆或做空；固定 283 股、历史截止 2026-11-05，`active_version=null`。

## 定义与覆盖

使用 R708 的 55 个配对月末融资快照，计算融资买入额占同日成交额；低向原始排名对核心日排名做 OLS 残差化，至少 30 个有效标的，残差高向固定 0.05。残差覆盖 304,725 / 309,319（98.5148%），信号期 2022-05-05 至 2026-11-05。

## 结果

训练三折 2x 平均增量年化超额为 −0.6120 个百分点，复合收益差为 −2.4842%；训练未入选，未进入 validation 确认程序。分折增量年化超额为 f1 +0.8870pp、f2 −0.3390pp、f3 −2.3840pp；平均增量 Sharpe 为 −0.0400。

| 组合 | 窗口 | 年化收益 | 年化超额 | 最大回撤 | Sharpe | 盈亏比 | 利润因子 | 交易数 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| R714 对照 | full | 19.11% | 18.79% | −15.59% | 1.28 | 1.89 | 2.62 | 195 |
| R761 候选 | full | 17.20% | 16.86% | −19.58% | 1.17 | 1.78 | 2.24 | 198 |
| R714 对照 | train | 30.07% | 30.61% | −11.12% | 1.78 | 2.46 | 4.49 | 117 |
| R761 候选 | train | 28.69% | 29.23% | −11.49% | 1.69 | 2.31 | 4.00 | 118 |

候选 full 2x 年化低 1.91pp，回撤深 3.99pp，Sharpe、盈亏比和利润因子均落后。残差化没有把融资流量变成可用的独立 alpha，保留为历史负知识，不调窗口、方向、权重或状态网格。

## 标准验证与限制

标准验证为 `standard_validation v1`：GBM 不适用、参数 MC `fixed_frozen`；因训练未入选，bootstrap 状态为 `not_run_as_confirmation`。R50 快照是本地重建代理；R708 是买入额占成交额代理，不是净融资或余额变化。观察集 v4 和 active 版本不变。

## 证据

- [冻结方案](2026-12-17-r761-margin-flow-residual-plan.md)。
- [预注册](../../data/factor_research/research/r761_margin_flow_residual_preregistration.json)。
- [结果 JSON](../../data/factor_research/research/r761_margin_flow_residual_result.json)与[结果 Markdown](../../data/factor_research/research/r761_margin_flow_residual_result.md)。
