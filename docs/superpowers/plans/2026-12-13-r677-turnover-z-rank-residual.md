# R677 design-only plan

1. 新增 R677 薄 runner/test，复用 R676V5 的稳定 runtime adapter、K7 prepared、
   formal guard、control replay、artifact builder 和 publisher；不复制工作台。
2. 候选固定为 `turnover_z_60d low rank-core-residual 0.05`；控制 12 条 R673
   equal manifest replay；候选 12 条新正式 run。
3. 冻结前完成 R661A 定义/PIT/coverage/lookahead、R676V5 prior negative、固定
   283、runtime/prepared matrix、residual helper 和 run budget 绑定。
4. 预注册文件名合法并以 `_preregistration.json` 结尾；参数图 prefix 必须为
   `r677_turnover_z_60d`，发布前用测试覆盖 contract target 和 attachment prefix。
5. 先 design/binding/payload、纯评分/选择、publish mock 和 preflight；不跑正式
   收益。冻结后再 preflight、12 条候选正式 run、12 条 control replay。
6. 发布后审计、Ruff、focused/full 测试、diff check、signed commit/push。无 winner
   停止 turnover surprise 轴，不扩同轴后缀。
