# R674 no-stop ablation plan

1. 写 R674 纯 run_plan/selection/validation/control subset tests；不跑组合收益。
2. 薄 runner 复用 R673/R673A 的 fixed score、manifest binding、config 检查和
   R664/R651 风险/发布模块；只新增 candidate formal wrapper 与 R674 选择。
3. control 12 条从 R673A attempt 的 equal 子集确定性 replay；不新增 run_id/manifest。
4. candidate 12 条用 `run_with_evidence`+formal guard；config 显式 stop_loss=None，
   重新生成 candidate prepared matrix并保留 axis/score。
5. 先 design/binding check，独立只读 review 后冻结 preregistration 并 push；
   preflight 通过后才跑 candidate 12 条；失败保留 attempt。
6. 发布结果/PNG/ledger/audit/研究史；全量后端、审计、Ruff、diff check；签名提交推送。
