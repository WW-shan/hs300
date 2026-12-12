# R675A recovery plan

1. 发现并验证 R675 的 12 条 vwap_bias candidate manifest，全部显式保留 -0.12 止损。
2. 复用 R673 equal 12 条 control manifest，不混入 score_weight。
3. 确定性 replay 24 条，匹配 summary/stats/trade count，不生成新 run_id/manifest。
4. 复用 R675 的 selection/validation/风险画像/标准图/ResearchLedger；修复发布前
   `_cost_view` 引用错误。
5. 先 design/preflight/独立只读 review，再冻结 R675A preregistration 并 push。
6. 发布结果/PNG/ledger/audit/研究史；全量测试、审计、Ruff、diff check、签名提交。
