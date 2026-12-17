# R794：R775 + 资产周转率高向 0.05 组合（修复 CONTROL_VARIANT 绑定后重开）

## 研究问题

R787 显示 `asset_turnover_ttm` 高向 raw 0.05 在 R714 上训练未入选，但 full 2x 18.90%/−11.94%/Calmar 1.58，相对 R714 只少 0.21pp 年化收益却改善 3.65pp 回撤。R788 已按同一假设预注册并完成 24 条路径，但在分析阶段因底层引擎模块副本的 `CONTROL_VARIANT` 仍指向 R714 `static13_cq`，`aggregate_fold_point` 找不到 R775 对照而 fail-closed；未写出结果、未发布台账。

本轮在显式绑定引擎级 `CONTROL_VARIANT` 后重开同一组合检验一次：把资产周转率高向 0.05 加入 R775，是否能在不显著牺牲收益的情况下提高 Calmar/降低回撤。

## 固定定义

- 对照：R775 `static13_cq_r769_r768_equal_blend`；R714 只作历史参照。
- 候选：`r775_plus_asset_turnover_ttm_high_w0p05`。
- 评分：`asset_rank = high percentile(asset_turnover_ttm)`；`candidate = (R775_score/100 + 0.05 × asset_rank) / 1.05 × 100`；asset 缺失保留 R775 分，不填零。
- 资产周转率：非金融池（剔除行业 48/49），TTM 营收/期初期末平均总资产，法定截止日+3 天 PIT。
- 权重：资产腿固定 0.05；R775 腿 1.0；不调 R769/R768 比例、不扩 0.10。
- 执行/窗口/成本同 R775；训练选择相对 R775；validation 一次确认；full 2x/3x 相对 R775，若 Calmar < R775 且 2x 超额 <2.0% 关闭。
- 失败即关闭资产周转轴与 R775+asset 组合；不测方向、权重、残差、行业中性、窗口或持有期网格。

## 与 R788 的唯一差异

在 runner 的 `_module()` 中同时设置 `arm.engine.CONTROL_VARIANT = CONTROL`。`aggregate_fold_point` 定义在引擎模块副本中，其模块级 `CONTROL_VARIANT` 是它读取对照 variant 的唯一来源；R788 只设置了外层 `arm.CONTROL_VARIANT`，没有设置 `arm.engine.CONTROL_VARIANT`，因此分析阶段仍使用 R714 对照名。其余评分、窗口、成本、停止规则与 R788 完全一致。

## 预注册与验收

- 研究类型 `diagnostic_simulation`；对照 R775 与候选各 12 条，共 24 条正式路径；共享证据链；结果 JSON/MD/PNG/台账/审计文档。
- 必须同时报告 R714 历史参照、R775 对照、候选 full 2x/3x 收益/回撤/Sharpe/Calmar，以及相对 R775 的训练/验证增量。
- 不联网、不采集、不做定时任务、不加杠杆、不做空、不激活组合、不生成订单；固定 283 股、截止 2026-11-05。
