# R754 前十流通股东自然人持股拥挤变化结果

R754 已发布至 ResearchLedger `lr_2c1fc84e4c8b68932f6c9027`，类型为 `diagnostic_simulation`，结论为 `diagnostic_only`。按[冻结方案](2026-12-17-r754-natural-holder-crowding-plan.md)在 R714 `static13_cq` 当前对照上运行 24 条正式路径（对照与候选各 12 条，覆盖 2x/3x/5x 与七个窗口）；全部经过共享 `run_with_evidence`、证据 guard、manifest/SHA、运行时绑定和 R714 对照分数核对。没有联网采集、定时任务、组合激活、订单、杠杆或做空；固定 283 股、历史截止 2026-11-05，`active_version=null`。

## 定义与覆盖

因子为相邻完整季度前十名流通股东中 `holder_type == 自然人股` 的 `free_float_ratio` 合计之差，方向固定为低，权重 0.05；较晚公告日后的首个项目交易日可见，缺失保持 R714 对照分。完整十名、唯一名次、非空姓名/持股比例/类型、公告日晚于报告期末且不晚于截止日才允许进入有效季度。

R87 源覆盖 283 个文件、76,926 行；7,271 个季度组中 7,246 个完整、25 个不完整，形成 6,948 个相邻完整季度配对。其中 3,024 个配对至少一期出现自然人股东，2,377 个配对变化非零。信号窗口全网格 309,319 行，有值 306,348 行，覆盖率 99.0395%；1,089 个可见信号日覆盖全部 283 只股票。

## 训练选择与验证

训练三折 2x 平均增量年化超额为 +0.0803 个百分点，但复合收益差为 -0.1688%；两项未同时严格为正，训练未入选，未进入 validation 确认程序。分折增量年化超额为 f1 +0.8710pp、f2 -0.6301pp、f3 0；f3 无增量使平均增量 Sharpe 不可识别，未把未知转成零或硬否决。validation 2x 与对照完全相同，recent 与对照收益曲线相同，但不能据此声称收益有效。

| 组合 | 窗口 | 年化收益 | 年化超额 | 最大回撤 | Sharpe | 利润因子 | 交易数 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| R714 对照 | full | 19.11% | 18.79% | −15.59% | 1.28 | 2.62 | 195 |
| R754 候选 | full | 15.74% | 15.39% | −18.53% | 1.07 | 2.16 | 196 |
| R714 对照 | train | 30.07% | 30.61% | −11.12% | 1.78 | 4.49 | 117 |
| R754 候选 | train | 28.15% | 28.70% | −11.63% | 1.66 | 4.39 | 116 |

候选 full 2x 年化比对照低 3.37pp，年化超额低 3.40pp，最大回撤深 2.94pp；full 3x 为 15.00%（对照 18.35%），full 5x 为 13.59%（对照 16.92%）。该负向结果保留为历史负知识，不调权、不晋级、不扩展方向、权重、状态或类别网格。

## 标准验证与限制

固定候选标准验证采用 `standard_validation v1`：GBM 不适用、参数 MC `fixed_frozen`；因训练未入选，bootstrap 状态为 `not_run_as_confirmation`。完整 24 条画像、选择协议和标准验证回执在结果 JSON。

R87 股东名单是本地查询日重建代理，公告日不能证明供应商原始发布时间；前十名名单会截断自然人身份，股东更名、名义持有人、类别口径和第十名边界变化未被消除。自然人占比变化与核心 `holder_top10_share_chg_qoq` 存在中等相关，未声称完全独立。固定当前 283 股存在幸存者、重复选择和重建代理偏差。观察集 v4 和 active 版本不变。

## 证据

冻结结果 Markdown 的“盈亏比”因显示键名错误显示为 `unknown`；已按研究规范新增[结果 Markdown amendment](../../data/factor_research/research/r754_natural_holder_crowding_v2_result_amendment_2026-12-17.md)，不修改冻结 JSON/MD、预注册或 runner。

- [冻结方案](2026-12-17-r754-natural-holder-crowding-plan.md)。
- [预注册 v1](../../data/factor_research/research/r754_natural_holder_crowding_preregistration.json)。
- [预注册 v2](../../data/factor_research/research/r754_natural_holder_crowding_v2_preregistration.json)。
- [结果 JSON](../../data/factor_research/research/r754_natural_holder_crowding_v2_result.json)与[结果 Markdown](../../data/factor_research/research/r754_natural_holder_crowding_v2_result.md)。
