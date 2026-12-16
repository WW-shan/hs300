# R755 现金分红 TTM 增长率低向复用结果

R755 已发布至 ResearchLedger `lr_96a141b2c15bd79d30d8d5dc`，类型为 `diagnostic_simulation`，结论为 `diagnostic_only`。按[冻结方案](2026-12-17-r755-dividend-growth-low-plan.md)在 R714 `static13_cq` 当前对照上运行 24 条正式路径（对照与候选各 12 条，覆盖 2x/3x/5x 与七个窗口）；全部经过共享 `run_with_evidence`、证据 guard、manifest/SHA、运行时绑定和 R714 对照分数核对。没有联网采集、定时任务、组合激活、订单、杠杆或做空；固定 283 股、历史截止 2026-11-05，`active_version=null`。

## 定义与覆盖

因子使用 `alt_hs300_v8_cutoff_2026_11_05` 的 `dividend_growth_ttm`，固定方向为低、权重 0.05，缺失保持 R714 对照分。信号窗口全网格 309,319 行，有值 273,760 行，覆盖率 88.5041%；1,093 个信号日全部可见，276 只股票至少有一天有值，35,559 行保持 null，不填零。

## 训练选择与验证

训练三折 2x 平均增量年化超额为 −1.3946 个百分点，复合收益差为 −3.6031%；两项未同时严格为正，训练未入选，未进入 validation 确认程序。分折增量年化超额为 f1 −7.4976pp、f2 −0.5480pp、f3 +3.8617pp；f1 增量 Sharpe 为 −3.3190，f3 为 +0.7337，但均值和复合项均不支持入选。validation 2x 与对照完全相同，recent 与对照收益接近，但不能据此声称收益有效。

| 组合 | 窗口 | 年化收益 | 年化超额 | 最大回撤 | Sharpe | 盈亏比 | 利润因子 | 交易数 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| R714 对照 | full | 19.11% | 18.79% | −15.59% | 1.28 | 1.89 | 2.62 | 195 |
| R755 候选 | full | 18.33% | 18.01% | −12.56% | 1.23 | 1.92 | 2.55 | 195 |
| R714 对照 | train | 30.07% | 30.61% | −11.12% | 1.78 | 2.46 | 4.49 | 117 |
| R755 候选 | train | 27.64% | 28.18% | −11.05% | 1.65 | 2.21 | 3.89 | 118 |

候选 full 2x 年化比对照低 0.78pp，年化超额低 0.78pp；最大回撤浅 3.03pp，Sharpe 低 0.05，盈亏比略高但利润因子略低。该回撤改善不足以补偿收益下降，且训练两项增量均为负，因此保留为历史负知识，不调权、不晋级、不反向、不扩展窗口或权重网格。

## 标准验证与限制

固定候选标准验证采用 `standard_validation v1`：GBM 不适用、参数 MC `fixed_frozen`；因训练未入选，bootstrap 状态为 `not_run_as_confirmation`。完整 24 条画像、选择协议和标准验证回执在结果 JSON。

扩展表是本地历史重建代理，快照日期不能声称严格首发公告时点；`dividend_growth_ttm` 与 `dividend_ttm_cash`、`dividend_yield` 属于股息家族但字段不同，未声称完全独立。固定当前 283 股存在幸存者、重复选择和重建代理偏差。观察集 v4 和 active 版本不变。

## 证据

- [冻结方案](2026-12-17-r755-dividend-growth-low-plan.md)。
- [预注册](../../data/factor_research/research/r755_dividend_growth_low_preregistration.json)。
- [结果 JSON](../../data/factor_research/research/r755_dividend_growth_low_result.json)与[结果 Markdown](../../data/factor_research/research/r755_dividend_growth_low_result.md)。
