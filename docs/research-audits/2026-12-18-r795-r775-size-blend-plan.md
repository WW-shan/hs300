# R795：R775 + 规模低向 0.05 组合（修复 CONTROL_VARIANT 绑定后重开）

## 研究问题

R784 显示 `log_float_mv` 低向 raw 0.05 在 R714 上训练平均增量 +0.6523pp、复合 +1.6302%，但 validation 与对照相同、full 仅 19.18% vs 19.11%，无独立风险补偿。按“单因子表现一般仍可检验互补价值”的规范，R785/R785A 已预注册同一组合（R775 + 规模低向 0.05），两次都在分析阶段因底层引擎模块副本的 `CONTROL_VARIANT` 仍指向 R714 `static13_cq`，`aggregate_fold_point` 找不到 R775 对照而 fail-closed；未写出结果、未发布台账。两次失败属于编排失败，不是组合收益负知识。

本轮在显式绑定引擎级 `CONTROL_VARIANT` 后重开同一组合检验一次：把规模低向 0.05 加入当前最高收益候选 R775，是否能在不显著恶化回撤的前提下提高成本后收益或 Calmar。

## 固定定义

- 对照：R775 `static13_cq_r769_r768_equal_blend`；R714 只作历史参照。
- 候选：`r775_plus_log_float_mv_low_w0p05`。
- 评分：`size_low_rank = 1 - percentile(rank(log_float_mv))`；`candidate = (R775_score/100 + 0.05 × size_low_rank) / 1.05 × 100`；size 缺失时保留 R775 分，不填零。
- 权重：规模腿固定 0.05；R775 腿权重 1.0；不扩 0.10、不调 R769/R768 比例。
- 执行：R775 原执行参数（10仓、行业3、前20、60日、止损−12%、等权、next-open、2x主/3x压/5x披露）；七个窗口同 R775。
- 训练选择只看相对 R775 的 f1/f2/f3 平均增量年化超额 >0 且三折复合增量 >0；validation 一次确认；full 2x/3x 相对 R775 年化超额 >0；若 full Calmar < R775 且 2x 超额 <2.0%，记 `no_risk_compensation`。
- 失败即关闭规模轴与 R775+size 组合：不测 0.10、不调 R769/R768 比例、不方向翻转、不 residual、不状态或持有期网格。

## 与 R785A 的唯一差异

在 runner 的 `_module()` 中同时设置 `arm.engine.CONTROL_VARIANT = CONTROL`。`aggregate_fold_point` 定义在引擎模块副本中，其模块级 `CONTROL_VARIANT` 是它读取对照 variant 的唯一来源；R785/R785A 只设置了外层 `arm.CONTROL_VARIANT`，没有设置 `arm.engine.CONTROL_VARIANT`，因此分析阶段仍使用 R714 对照名。其余评分、窗口、成本、停止规则与 R785A 完全一致。

## 预注册与验收

- 研究类型 `diagnostic_simulation`；对照 R775 与候选各 12 条，共 24 条正式路径；共享证据链；结果 JSON/MD/PNG/台账/审计文档。
- 必须同时报告 R714 历史参照、R775 对照、候选 full 2x/3x 收益/回撤/Sharpe/Calmar，以及相对 R775 的训练/验证增量。
- 不联网、不采集、不做定时任务、不加杠杆、不做空、不激活组合、不生成订单；固定 283 股、截止 2026-11-05。
