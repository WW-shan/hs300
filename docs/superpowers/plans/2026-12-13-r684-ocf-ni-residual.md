# R684 design-only plan

1. 新增 R684 薄 runner/test，复用 R677A 的稳定 runtime adapter、K7 prepared、
   formal guard、control replay、artifact builder 和 publisher；不复制工作台，
   不修改任何既有 runner、prereg、result、attempt、ledger 或文档。
2. 候选固定为 `ocf_ni high rank-core-residual 0.05`；控制 12 条 R673 equal
   manifest replay；候选 12 条新正式 run。
3. 冻结前完成 R661A 定义/PIT/四窗口 coverage/lookahead、
   `candidate_eligible=false`、`candidate_decision=null`、
   `candidate_decision_reason=null` 与
   `same_axis_prior_component:uf_cash_quality`、`declared_high` 方向（sign +1）、
   固定 283、runtime/prepared matrix、residual helper 和 run budget 绑定。
4. 完整绑定 R683/R682/R681/R680/R679/R678/R677A/R676V5/R661A/R673A/R657A；
   R683 必须记录为 prior watch candidate（train winner, validation
   not_confirmed），不得写成 negative/no-winner；披露 uf_cash_quality/K7
   cash-quality 同轴不是独立确认样本，并披露 baseline signed corr `0.201015`
   与物化后的 raw/residual 日均 rank 相关。
5. 设置 `MIN_EVENT_SPARSE_WINDOW_COVERAGE` 为实际最低 candidate 窗口 coverage
   `0.933582`，并在 payload/result 中显式披露 coverage-limited、不零填充。
6. 预注册文件名合法并以 `_preregistration.json` 结尾；参数图 prefix 必须为
   `r684_ocf_ni`，发布操作为 `r684_ocf_ni_published`，发布前用测试覆盖
   contract target 和 attachment prefix。
7. negative_knowledge 必须按实际 selection/validation 结果条件生成，不能复制
   静态 "No winner" 模板。
8. 验证仅执行 `ruff check/format`、focused pytest、`--design-check`、
   `--binding-check` 和内存 `_preregistration_payload`；design-check 不得创建
   R684 data，且 R683/R682/R681 字节保持变化前后一致。
9. 不 freeze、不运行 `--run`、不发布结果、不 commit、不 push。无 winner 时停止
   ocf_ni 同轴，不扩 raw/low/0.10/blend/state gate/期限/权重网格。
