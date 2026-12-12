# R673A R673 score_weight 失败恢复诊断

## 边界

R673 的冻结预注册和 24 条正式 manifest 已完成，但在发布前的 runner-local
Sharpe 约定检查失败。原始 attempt 保留，不删除、不改写。R673A 只恢复这次
失败：从原始 24 条 manifest 的完整 config 确定性 replay，检查每条 replay 的
summary 与 manifest `result_summary` 一致，然后重新计算选择、validation、风险
画像和标准参数图。

R673A 不新增正式回测 run、不生成新 manifest、不改变因子、方向、分权、窗口、
成本、执行、选择或 validation 规则，也不生成订单/纸面目标/active version。
只使用截至 `2026-11-05` 的本地历史数据；不联网、不采集、不创建定时任务。

## 证据血缘

- 原始 attempt：`data/factor_research/research/r673_runtime_score_weight_attempt.json`
  SHA-256 `86748b940cfa00ea3a79841525a6209185efa833d9a3032398e1f288804bf4aa`。
- 原始预注册 SHA-256：`c5bfba5f3d629bd184e6bf1166ac83429db7e37fb28464d4da0cd5838252e87f`。
- 原始 runner SHA-256：`16b5bcde458c376474fc08ba2b806b15fa55a0e7b1ae9f5fede5eeb469ca9f2b`。
- R673A 预注册必须保存原始 attempt hash、原始预注册/runner hash、24 条
  manifest 的 run_id/path/hash/result_summary 和 manifest set hash。
- 每条 replay 必须核对 manifest config、run_id、manifest hash、result_summary
  以及 trades 数量；失败不得发布。
- `portfolio_binding_required=true`，并继续绑定固定 283、score exact、当前
  backend runtime 和 Tivelo score_weight simulator hash。

## 结论边界

R673A 是 `diagnostic_simulation`，结论只能是 `diagnostic_only`。即使
validation 双正，也不能声称独立 OOS、生产可用或 active。固定当前成分池的
幸存者偏差、原始 R673 的非独立样本和 replay 非新证据限制继续披露。
