# R780A ROE 最新值低向 raw 0.05 结果

## 结论

R780A 在 R714 `static13_cq` 上测试 `roe_latest` 低向 raw 0.05，24 条正式路径全部走共享证据链。因子窗口覆盖 99.95%，基线重建误差 0。训练三折平均增量年化超额 **+0.3804pp**、三折复合增量 **+1.5101%**，f1/f2/f3 为 −0.0480pp / +0.4308pp / +0.7583pp，训练入选；但 validation 候选年化超额 **−21.41%**、对照 −15.26%，候选减对照 **−6.16pp**，未确认。full 2x 候选 **17.65% / −15.20% / Sharpe 1.21 / Calmar 1.16**，对照 **19.11% / −15.59% / 1.28 / 1.23**；收益下降约 1.46pp，仅换取约 0.39pp 回撤改善，full 3x 也低于对照。

- 结果：`data/factor_research/research/r780a_roe_latest_result.json`（SHA-256 `0a5fad0ab96161b494c8cce616725684ea52291f59e0d93a6cb5e491c98c5de3`）
- 预注册：`data/factor_research/research/r780a_roe_latest_preregistration.json`
- 台账：`lr_c6dc9c978b064ceb70757e84`（ResearchLedger #472）
- 恢复说明：R780 正式运行完成后因报告函数字段错误中止，未发布结果/台账；R780A 只修报告层并重跑，研究定义不变。

## 处置

训练入选但 validation 未确认、full 收益与成本路径均弱于对照，记 `train_selected_validation_unconfirmed` + `full_path_or_cost_failed`。关闭 ROE/价值同轴扩展：不再测试 roe_latest 的 0.05→0.10、方向翻转、residual、blend、状态门控或 ROE/PB 同轴变体。保留 `roe_latest` 低向定义和本轮证据为历史负知识；下一步转向下一独立轴。R714 仍是唯一当前对照，R775 仍是最高收益/最高 Calmar 研究候选，全部 `active_version=null`。
