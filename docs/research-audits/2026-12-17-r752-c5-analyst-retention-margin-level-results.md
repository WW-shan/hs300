# R752 C5 机构留存与低融资买盘拥挤结果

R752 已发布至 ResearchLedger #443，类型为 `diagnostic_simulation`，结论为 `diagnostic_only`。按[冻结方案](2026-12-17-r752-c5-analyst-retention-margin-level-plan.md)在 R714 当前对照上运行 24 条正式路径（对照与 C5 候选各 12 条，覆盖 2x/3x/5x 与七个窗口）；全部经过共享 `run_with_evidence`、证据 guard、manifest/SHA 与运行时绑定。没有 IC 网格、联网采集、定时任务、组合激活或订单；固定 283 股、历史截止 2026-11-05，`active_version=null`。

## 定义与覆盖

C5 将 R712 相邻 60 日券商覆盖机构留存率高向排名，与 R708 月末融资买入占成交额水平低向排名，在两端同日均有效时等权，再对联合值做高向排名；固定高向 0.05，任一端缺失保持 R714 对照分。R708 使用共享快照时钟严格在快照后的首个项目交易日生效，新快照缺股清空旧值。R47 两市档案约束使末 14 个信号日不可用；无收益覆盖审查为 285,478 / 309,319 股票日（92.2924%）、1,079 个有效信号日，设计检查在 `candidate_panel` 非空行情上得到 92.3862%，分母与冻结全网格差异已如实记录。

## 训练选择与验证

训练三折平均增量年化超额为 +0.1572pp，三折复合收益差为 −0.2408pp；两项未同时严格为正，训练未入选，未进入 validation 确认程序。分折增量年化超额为 f1 +1.5497pp、f2 −1.0781pp、f3 0；f3 无增量使平均增量 Sharpe 不可识别，未把未知转成零或硬否决。validation 2x 年化超额为 −18.74%（对照 −15.26%），recent 与对照收益曲线相同，但不能据此声称收益有效。

| 组合 | 窗口 | 年化收益 | 年化超额 | 最大回撤 | Sharpe | 盈亏比 | 利润因子 | 交易数 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| R714 对照 | train | 30.07% | 30.61% | −11.12% | 1.78 | 2.46 | 4.49 | 117 |
| C5 候选 | train | 27.72% | 28.27% | −12.20% | 1.69 | 2.25 | 3.96 | 118 |
| R714 对照 | validation | 12.11% | −15.26% | −6.52% | 0.99 | 1.72 | 1.86 | 40 |
| C5 候选 | validation | 8.38% | −18.74% | −7.78% | 0.71 | 1.43 | 1.54 | 40 |
| R714 对照 | recent | −1.99% | 7.19% | −16.59% | −0.10 | 1.12 | 0.87 | 51 |
| C5 候选 | recent | −1.99% | 7.19% | −16.59% | −0.10 | 1.12 | 0.87 | 51 |
| R714 对照 | full | 19.11% | 18.79% | −15.59% | 1.28 | 1.89 | 2.62 | 195 |
| C5 候选 | full | 17.54% | 17.21% | −15.96% | 1.21 | 1.75 | 2.35 | 198 |

C5 full 2x 年化比对照低 1.57pp，最大回撤深 0.37pp；full 3x 为 16.76%（对照 18.35%），full 5x 为 15.29%（对照 16.92%）。该交互没有在训练、验证或全期带来有补偿的收益改善，保留为历史负知识，不调权、不晋级、不扩展 C5 权重或状态网格。C5 不等同于 C1/C3，不能由 C1/C3 的重叠结果推断。

## 标准验证与限制

固定候选标准验证采用 `standard_validation v1`：GBM 不适用、参数 MC `fixed_frozen`；按真实冻结权益曲线执行 moving-block bootstrap，并发布三张 PNG 与 sidecar。完整 24 条画像、选择协议和标准验证回执在结果 JSON；标准验证仅作条件历史不确定性披露，不是独立样本外证明。

R47 缺少原始发布时间，2026-10-14 后两市档案不完整；R50 买入占比是融资买盘代理且没有完整偿还量，不能解释为净融资或余额变化。R712/R708 共享机构/融资字段可能存在重复暴露；财务、行业、价格均为本地修订或重建快照，仍有幸存者偏差和验证期重复使用限制。观察集 v4 和 active 版本不变。

## 证据

- [预注册方案](../../data/factor_research/research/r752_c5_analyst_retention_margin_level_preregistration.json)。
- [结果 JSON](../../data/factor_research/research/r752_c5_analyst_retention_margin_level_result.json)与[结果 Markdown](../../data/factor_research/research/r752_c5_analyst_retention_margin_level_result.md)。
- 标准验证附件：`r752_c5_analyst_retention_margin_level_parameter_paths.png`、`r752_c5_analyst_retention_margin_level_parameter_pareto.png`、`r752_c5_analyst_retention_margin_level_parameter_bootstrap.png`。
