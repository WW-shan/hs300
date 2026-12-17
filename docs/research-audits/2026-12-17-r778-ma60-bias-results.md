# R778 MA60 乖离低向固定 0.05 结果

## 结论

R778 按冻结方案在 R714 `static13_cq` 当前对照上测试 `ma60_bias` 低向 raw 0.05，共 24 条正式路径。因子窗口覆盖 100%，R714 基线重建最大误差 0，全部路径走共享 `run_with_evidence()`、证据 guard、manifest/SHA 与运行时绑定。

训练三折平均增量年化超额 **−1.4697pp**、三折复合增量收益 **−4.7547%**；f1/f2/f3 增量年化超额分别为 −6.0804pp / −2.1906pp / +3.8617pp，两项训练选择条件均未满足，`selected_variant=null`，validation 未进入确认程序。full 2x 候选年化 **16.74%**、最大回撤 **−14.77%**、Sharpe 1.16、Calmar 1.13；对照 19.11%/−15.59%/1.28/1.23。候选以约 2.37pp 年化收益换取约 0.81pp 回撤改善，收益下降更大，不构成收益增强或足够风险补偿；full 3x 同样低于对照（15.94% vs 18.35%）。

- 结果：`data/factor_research/research/r778_ma60_bias_result.json`（SHA-256 `680afa5e0fb02ecd5836710625b035f91eeeac1571d9a43ffa78a2a3912e8f57`）
- 预注册：`data/factor_research/research/r778_ma60_bias_preregistration.json`
- 台账：`lr_5846d7822aa08d6bd8f2dbe4`（ResearchLedger #470）
- 正式路径：24 条（候选与对照各 12 条，覆盖 2x/3x/5x 与七个窗口）；无参数搜索、无新数据、无定时任务、`active_version=null`。

## 处置

按预注册停止规则，训练增量未通过，记 `train_increment_failed`；**关闭 ma60/macd/ema60/momentum 中周期反转同族扩展**：不再测试 0.05→0.10、方向翻转、residual、blend、state gate 或窗口/持有期网格。`ma60_bias` 保留为历史负知识；`macd_dif_pct` 因与 ma60 日度秩相关约 0.94 且同属中周期反转代理，不再单独测试。只有新的经济字段、信息集或新的可证伪机制才允许重新预注册。R714 仍是唯一当前对照，R775 仍是最高收益/最高 Calmar 研究候选，全部 `active_version=null`。
