# R685 design-only plan

1. 新增 R685 薄 runner/test，复用 R677A 的稳定 runtime adapter、K7 prepared、
   formal guard、control replay、artifact builder 和 publisher；不复制工作台，
   不修改任何既有 runner、prereg、result、attempt、ledger 或文档。
2. 候选固定为 `ext_alt_hs300_dividend_ttm_cash low rank-core-residual 0.05`；
   控制 12 条 R673 equal manifest replay；候选 12 条新正式 run。
3. 冻结前完成 R661A 定义/PIT/四窗口 coverage/lookahead、
   `candidate_eligible=true`、`candidate_decision=weak_diagnostic`、
   `candidate_decision_reason=candidate_cap_reached`、`axis={}`、
   `candidate_ineligibility_reason=null`、train-only reversed 方向
   （`selected_sign=-1`，相对 `declared_high`）、固定 283、runtime/prepared
   matrix、residual helper 和 run budget 绑定。
4. 完整绑定 R684/R683/R682/R681/R680/R679/R678/R677A/R676V5/R661A/R673A/
   R657A/R581/R634A（并绑定 R663C 候选复审参考）；R683 必须记录为 prior watch
   candidate（train winner, validation not_confirmed），不得写成
   negative/no-winner；R581/R634A/R663C 必须作为股息家族 prior negative/review
   披露，记录 `dividend_yield` train max abs corr `0.559251`、R661A
   `max_abs_candidate_corr=0.018694`、baseline signed corr `0.153215` 与物化后的
   raw/residual 日均 rank 相关（binding-check 实测 mean/mean_abs/max_abs =
   `0.9791886726519529 / 0.9791886726519529 / 0.99995244215573`），不得声称完全
   独立。
5. 设置 `MIN_EVENT_SPARSE_WINDOW_COVERAGE` 为 binding-check 实际最低 candidate
   窗口 coverage：f1 `0.936547`（full/train/validation/recent/f1/f2/f3 =
   `0.945613/0.941057/0.955720/0.949789/0.936547/0.942417/0.942769`）；没有窗口
   低于 `0.90`，并在 payload/result 中显式披露 coverage-limited、不零填充。
6. 预注册文件名合法并以 `_preregistration.json` 结尾；参数图 prefix 必须为
   `r685_dividend_ttm_cash`，发布操作为
   `r685_dividend_ttm_cash_published`，发布前用测试覆盖 contract target 和
   attachment prefix。
7. negative_knowledge 必须按实际 selection/validation 结果条件生成，不能复制
   静态 "No winner" 模板。
8. 验证仅执行 `ruff check/format`、focused pytest、`--design-check`、
   `--binding-check` 和内存 `_preregistration_payload`；design-check 不得创建
   R685 data，且 R684/R683/R682 字节保持变化前后一致。
9. 不 freeze、不运行 `--run`、不发布结果、不 commit、不 push。无 winner 时停止
   dividend_ttm_cash 同轴，不扩 raw/high/0.10/blend/state gate/期限/权重网格。
