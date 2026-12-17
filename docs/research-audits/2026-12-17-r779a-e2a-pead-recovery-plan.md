# R779A：R779 E2a 预注册绑定恢复

## 背景

R779 已冻结并推送 `e923623f`，但在 `--run` 的冻结绑定校验处以 `R779 binding drift` fail-closed：冻结前后两次构建的 `parameters.score_diagnostics.residual_diagnostics.ols_by_window` 中，少数 OLS 截距出现约 1e-16 的浮点求和顺序差异（recent 0.5369591097505251 vs ...52、train 0.4936663280235684 vs ...56）。该差异不改变因子、评分、候选、窗口或任何选择规则，也未产生新的 backtest、run_id 或 ledger 记录。

## 恢复内容

- 研究定义与 R779 完全一致：E2a `e2a_first_report_abn20`，R80 真实首发日，20 日携带，≥30 只事件门控，core 残差，high 0.05，R714 `static13_cq` 对照。
- 唯一修改：预注册只绑定确定性 `score_diagnostics_summary`（覆盖、事件数、≥30 日比例、baseline 误差、raw/residual 相关均值等），不再绑定包含 OLS 截距全精度浮点的完整 diagnostics；完整 diagnostics 继续写入结果 JSON 的 `score_diagnostics`。
- 恢复轮沿用 R779 的 plan、事件过滤规则、执行参数、窗口、成本、停止规则和硬数据门槛；不改变研究假设。
- 新文件：`scripts/research_r779a_e2a_pead_recovery.py`、`backend/tests/test_research_r779a_e2a_pead_recovery.py`、本恢复计划；新预注册 `r779a_e2a_pead_recovery_preregistration.json`。

## 验收

- 重新冻结并推送后运行 24 条正式路径；结果 JSON/MD 与标准验证附件发布到 ResearchLedger。
- 若训练增量不满足两项严格正值、validation 未确认、full 2x/3x 路径失败或无风险补偿，则按 R779 停止规则关闭 E2a/E2b 同族扩展，不扩权重、不延长携带期、不反向、不扩网格。
- 不联网、不采集新数据、不做定时任务、不加杠杆、不做空、不激活组合、不生成订单。

## 停止条件

若 R779A 仍出现绑定漂移、R80/价格/基准哈希不一致或正式路径证据不完整，则保留为不可验证，不发布收益结论。
