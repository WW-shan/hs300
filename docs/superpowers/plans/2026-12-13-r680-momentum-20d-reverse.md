# R680 design-only plan

1. 新增 R680 薄 runner/test，复用 R679 的稳定发布链、event-sparse fail-closed
   loader、parameter artifact、publisher 与 audit 语义；候选评分改用 R675 的 raw
   `candidate_rank_frame` / `_materialize_candidate_scores`，删除全部 residual-only
   字段与检查。
2. 候选固定为 `momentum_20d low raw 0.05`；控制 12 条 R673 equal manifest replay；
   候选 12 条新正式 run。
3. 冻结前完成 R661A 定义/PIT/coverage/lookahead、`candidate_eligible=true`、
   `candidate_decision=weak_diagnostic`（`candidate_cap_reached`）、
   `max_abs_candidate_corr=0.564731`、无同轴 peer、R679/R678/R677A/R676V5 prior
   negative、固定 283、runtime/prepared matrix、raw helper 和 run budget 绑定。
4. 预注册文件名合法并以 `_preregistration.json` 结尾；参数图 prefix 必须为
   `r680_momentum_20d`，发布前用测试覆盖 contract target 和 attachment prefix。
5. 先 design/binding/payload、纯评分/选择、publish mock 和 preflight；不跑正式
   收益。冻结后再 preflight、12 条候选正式 run、12 条 control replay。
6. 发布后审计、Ruff、focused/full 测试、diff check、signed commit/push。无 winner
   停止 `momentum_20d` 轴，不扩同轴后缀。
