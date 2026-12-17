# R779B：R779 E2a 预注册绑定二次恢复

## 背景

R779 与 R779A 均在 `--run` 的冻结绑定校验处以 `binding drift` fail-closed，未产生任何 backtest、run_id 或 ledger 记录。根因是基础预注册模板在 `parameters.score_diagnostics` 中保留了完整残差 OLS 诊断，其截距在两次构建间有约 1e-16 的求和顺序差异。R779B 仅移除该非确定性字段，保留确定性 `score_diagnostics_summary`；研究定义、因子、权重、事件过滤、窗口、执行参数、硬数据门槛和停止规则与 R779 完全一致。

## 恢复内容

- 新文件：`scripts/research_r779b_e2a_pead_recovery.py`、`backend/tests/test_research_r779b_e2a_pead_recovery.py`、本计划、`r779b_e2a_pead_recovery_preregistration.json`。
- 预注册 `parameters` 不再包含完整 `score_diagnostics`，只保留确定性摘要；完整诊断写入结果 JSON 的 `score_diagnostics`。
- 其余内容逐字沿用 R779/R779A：E2a `e2a_first_report_abn20`，R80 真实首发日，20 日携带，≥30 只事件门控，core 残差，high 0.05，R714 `static13_cq` 对照。

## 验收与停止

- 重新冻结并推送后运行 24 条正式路径；结果 JSON/MD 与标准验证附件发布到 ResearchLedger。
- 若训练增量、validation、full 2x/3x 或风险补偿失败，按 R779 停止规则关闭 E2a/E2b 同族扩展；不扩权重、不延长携带期、不反向、不扩网格。
- 若 R779B 仍出现绑定漂移或 R80/价格/基准哈希不一致，则保留为不可验证，不再重复构建同一轮。
