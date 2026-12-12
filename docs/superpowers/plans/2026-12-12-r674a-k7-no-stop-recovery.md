# R674A recovery plan

1. 读取 R674 attempt 和 12 条 no-stop manifest，验证 config 显式 stop_loss=None。
2. 过滤并验证 R673 equal 12 条 control manifest，不混入 score_weight。
3. 确定性 replay 24 条，匹配 summary/stats/trade count，不生成新 run_id/manifest。
4. 复用 R674 选择、风险画像、标准参数图和 ResearchLedger；修复 R674 发布前的
   `_cost_view` 引用错误。
5. 先 design/preflight 和独立只读 review，再冻结 R674A preregistration 并 push。
6. 发布结果/PNG/ledger/audit/研究史；全量测试、审计、Ruff、diff check、签名提交。
