# R779B E2a 财务公告异常反应 20 日延续结果

## 结论

R779B 按冻结方案在 R714 `static13_cq` 上测试 E2a `e2a_first_report_abn20` 高向残差 0.05。R80 真实定期报告首发日覆盖 4,806/4,811 = **99.90%**，有效股票 283 只；20 日携带下每日有效事件股票数 min/p10/median/p90/max = 0/0/5/274/283，≥30 只的交易日 431/1,093 = **39.43%**，满足硬数据门槛。因子与 20 日动量、5 日反转、60 日反转的日均秩相关为 +0.293 / −0.139 / −0.152，未触发同轴停止阈值。R80 树 SHA-256 为 `6a3f18c3d8a348c11889d9d2c5e2284ffa62013369765225244a34572e9c3214`。

训练三折平均增量年化超额 **−1.3267pp**、三折复合增量收益 **−5.2769%**；f1/f2/f3 增量年化超额分别为 0.00pp / −1.7520pp / −2.2280pp，两项训练选择条件均未满足，`selected_variant=null`，validation 未进入确认程序。full 2x 候选年化 **18.72%**、最大回撤 **−16.33%**、Sharpe 1.26、Calmar 1.15；对照 19.11%/−15.59%/1.28/1.23。候选收益更低且回撤更深，不构成收益增强或风险补偿；full 3x 同样弱于对照（17.98% vs 18.35%）。

- 结果：`data/factor_research/research/r779b_e2a_pead_recovery_result.json`（SHA-256 `9f533fc667785ec080ef8ee7fb26ab1640be870504371ff9b88c6c3620163c09`）
- 预注册：`data/factor_research/research/r779b_e2a_pead_recovery_preregistration.json`
- 台账：`lr_869191539518af26d7cb7b16`（ResearchLedger #471）
- 正式路径：24 条（候选与对照各 12 条，覆盖 2x/3x/5x 与七个窗口）；无参数搜索、无新数据、无定时任务、`active_version=null`。
- 恢复说明：R779 与 R779A 均在正式运行前的冻结绑定校验处因 1e-16 级残差 OLS 截距浮点漂移 fail-closed，未产生 backtest/run_id/ledger；R779B 只移除预注册中的完整非确定性 diagnostics，保留确定性摘要，研究定义不变。详见 R779A/R779B 恢复计划。

## 事件轴处置

按预注册停止规则，训练增量未通过，记 `train_increment_failed`；**关闭 E2a/E2b 及相关事件轴扩展**：不再测试 0.05→0.10、20→60 日携带、方向翻转、raw↔residual、行业中性变体、E2b 或其他公告事件窗口/持有期网格。R80 的真实首发日数据与 E2a 定义保留为历史负知识；只有新的数据 vintage、新的财务首发值 vintage 或新的可证伪机制才允许重新预注册。R714 仍是唯一当前对照，R775 仍是最高收益/最高 Calmar 研究候选，全部 `active_version=null`。
