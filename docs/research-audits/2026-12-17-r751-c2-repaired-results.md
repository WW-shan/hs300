# R751 C2 修复后的机构覆盖与融资背离结果

R751 已发布至 ResearchLedger #442，类型为 `diagnostic_simulation`，结论为 `diagnostic_only`。按[冻结方案](2026-12-17-r751-c2-repaired-plan.md)在 R714 当前对照上运行 24 条正式路径（对照与 C2 修复候选各 12 条，覆盖 2x/3x/5x 与七个窗口）；全部经过共享 `run_with_evidence`、证据 guard、manifest/SHA 与运行时绑定。没有 IC 网格、联网采集、定时任务、组合激活或订单；固定 283 股、历史截止 2026-11-05，`active_version=null`。

## 定义与无收益修复检查

R751 是修复月份连续性和次交易日可见时点后的 C2 新定义，不是冻结 R726 C1 的严格反向：覆盖变化按低向排名，严格相邻月份融资买入占比变化按高向排名，两者等权后做高向排名，权重固定 0.05。R47 覆盖不足和 R50 缺股不补零；当前快照缺股会清空旧值，不跨缺月沿用。

冻结前无收益 smoke 显示：修复后的 C2 联合值有 289,547 个非空股票日、1,039 个有效信号日，有效日宽度 260–283 股；相对 1,093×283 全期分母覆盖约 93.61%。旧 R726 对齐有 290,123 个非空股票日、1,040 日，两者 80,994 个股票日发生日期或数值差异；修复后首个可用交易日为 2022-07-01。该检查不含 IC、收益或持仓结论。

## 训练选择与结果

训练三折平均增量年化超额为 −1.2191pp，三折复合收益差为 −3.8108pp；两项均不满足严格为正，训练未入选，未进入 validation 确认程序。分折增量年化超额分别为 f1 −5.4176pp、f2 −1.7022pp、f3 +3.4625pp；平均增量 Sharpe 为 −1.0487，最差折最大回撤 −11.4055%。

| 组合 | 窗口 | 年化收益 | 年化超额 | 最大回撤 | Sharpe | 盈亏比 | 利润因子 | 交易数 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| R714 对照 | train | 30.07% | 30.61% | −11.12% | 1.78 | 2.46 | 4.49 | 117 |
| C2 修复候选 | train | 25.97% | 26.52% | −10.53% | 1.57 | 1.96 | 3.51 | 119 |
| R714 对照 | validation | 12.11% | −15.26% | −6.52% | 0.99 | 1.72 | 1.86 | 40 |
| C2 修复候选 | validation | 12.11% | −15.26% | −6.52% | 0.99 | 1.72 | 1.86 | 40 |
| R714 对照 | recent | −1.99% | 7.19% | −16.59% | −0.10 | 1.12 | 0.87 | 51 |
| C2 修复候选 | recent | −1.99% | 7.19% | −16.59% | −0.10 | 1.12 | 0.87 | 51 |
| R714 对照 | full | 19.11% | 18.79% | −15.59% | 1.28 | 1.89 | 2.62 | 195 |
| C2 修复候选 | full | 16.83% | 16.49% | −14.43% | 1.15 | 1.69 | 2.29 | 198 |

C2 候选的 full 2x 年化比对照低 2.28pp，回撤收窄 1.16pp；full 3x 为 16.11%（对照 18.35%），full 5x 为 14.59%（对照 16.92%）。validation 与 recent 的收益曲线哈希与对照相同，但交易哈希不同；这不能解释为收益改善。成本后收益没有补偿更高的交易路径，候选保留为历史负知识/风险线索，不调权、不晋级，也不把它包装成独立因子或 C1 的严格反向。

## 标准验证与限制

固定候选标准验证采用 `standard_validation v1`：GBM 不适用、参数 MC `fixed_frozen`；按真实冻结权益曲线执行 moving-block bootstrap，并发布三张 PNG 与 sidecar。完整 24 条画像、选择协议和标准验证回执在结果 JSON；标准验证只是条件历史不确定性披露，不是独立样本外证明。

R47 缺少原始发布时间，2026-10-14 后两市档案不完整；R50 是融资买盘代理且没有完整偿还量，不能解释为净融资或余额变化。财务/行业/价格均为本地最后修订或重建快照，仍有幸存者偏差和重复使用验证期限制。B/C 组其他方向不因本轮结果自动扩展。

## 证据

- [预注册方案](../../data/factor_research/research/r751_c2_analyst_margin_divergence_repaired_preregistration.json)。
- [结果 JSON](../../data/factor_research/research/r751_c2_analyst_margin_divergence_repaired_result.json)与[结果 Markdown](../../data/factor_research/research/r751_c2_analyst_margin_divergence_repaired_result.md)。
- 标准验证附件：`r751_c2_analyst_margin_divergence_repaired_parameter_paths.png`、`r751_c2_analyst_margin_divergence_repaired_parameter_pareto.png`、`r751_c2_analyst_margin_divergence_repaired_parameter_bootstrap.png`。
