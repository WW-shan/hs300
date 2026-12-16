# R756 股权融资供给 180 日低拥挤复用结果

R756 已发布至 ResearchLedger `lr_53abdcc0adba8c0d1d281815`，类型为 `diagnostic_simulation`，结论为 `diagnostic_only`。按[冻结方案](2026-12-17-r756-equity-supply-low-reuse-plan.md)在 R714 `static13_cq` 当前对照上运行 24 条正式路径（对照与候选各 12 条，覆盖 2x/3x/5x 与七个窗口）；全部经过共享 `run_with_evidence`、证据 guard、manifest/SHA、运行时绑定和 R714 对照分数核对。没有联网采集、定时任务、组合激活、订单、杠杆或做空；固定 283 股、历史截止 2026-11-05，`active_version=null`。

## 定义与覆盖

因子使用 `alt_hs300_v8_cutoff_2026_11_05` 的 `equity_supply_ratio_180d_low`，固定方向为 high、权重 0.05，缺失保持 R714 对照分。信号窗口全网格 309,319 行，有值 309,319 行，覆盖率 100%；1,093 个信号日和全部 283 只股票均有值，无缺失、无填零。

## 训练选择与验证

训练三折 2x 平均增量年化超额为 +0.2625 个百分点，但复合收益差为 −0.2768%；两项未同时严格为正，训练未入选，未进入 validation 确认程序。分折增量年化超额为 f1 +2.3685pp、f2 −1.5810pp、f3 0；f1 增量 Sharpe 为 +1.8496，f2 为 −1.2234，f3 无增量使平均增量 Sharpe 不可识别，未把未知转成零或硬否决。validation 2x 与对照接近但超额为负，recent 与对照收益曲线相同，不能据此声称收益有效。

| 组合 | 窗口 | 年化收益 | 年化超额 | 最大回撤 | Sharpe | 盈亏比 | 利润因子 | 交易数 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| R714 对照 | full | 19.11% | 18.79% | −15.59% | 1.28 | 1.89 | 2.62 | 195 |
| R756 候选 | full | 17.22% | 16.88% | −13.19% | 1.16 | 1.82 | 2.37 | 195 |
| R714 对照 | train | 30.07% | 30.61% | −11.12% | 1.78 | 2.46 | 4.49 | 117 |
| R756 候选 | train | 26.40% | 26.95% | −12.22% | 1.58 | 2.34 | 3.79 | 119 |

候选 full 2x 年化比对照低 1.89pp，年化超额低 1.91pp；最大回撤浅 2.40pp，Sharpe 低 0.12，盈亏比和利润因子均略低。该回撤改善不足以补偿收益下降，且训练复合增量为负，因此保留为历史负知识，不调权、不晋级、不反向、不扩展窗口或权重网格。

## 标准验证与限制

固定候选标准验证采用 `standard_validation v1`：GBM 不适用、参数 MC `fixed_frozen`；因训练未入选，bootstrap 状态为 `not_run_as_confirmation`。完整 24 条画像、选择协议和标准验证回执在结果 JSON。

扩展表是本地历史重建代理，快照日期不能声称严格首发公告时点；字段已反向，high 表示股权融资供给较低。`equity_supply_ratio_180d_low` 曾在 R564 的复合资本配置控制中使用，但本轮是在 R714 上作为独立因子检验。固定当前 283 股存在幸存者、重复选择和重建代理偏差。观察集 v4 和 active 版本不变。

## 证据

- [冻结方案](2026-12-17-r756-equity-supply-low-reuse-plan.md)。
- [预注册](../../data/factor_research/research/r756_equity_supply_low_reuse_preregistration.json)。
- [结果 JSON](../../data/factor_research/research/r756_equity_supply_low_reuse_result.json)与[结果 Markdown](../../data/factor_research/research/r756_equity_supply_low_reuse_result.md)。
