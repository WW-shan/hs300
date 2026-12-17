# R780：ROE 最新值低向 raw 0.05

## 研究问题

R661A 的 `roe_latest` 覆盖 99.95%、train partial NW t=1.932、baseline corr 0.026，训练方向反转为低向；此前主要出现在 `uf_ep_roe_pb` 等复合公式与统计筛选中，尚未在当前 R714 `static13_cq` 上作为独立 0.05 候选正式检验。本轮检验：低 ROE 方向是否包含独立于现有核心/现金质量/价值复合的收益信息。

## 固定定义

- 因子：`roe_latest`（本地财务指标快照的 ROE 最新值），PIT 由 `financial_pit_date` 与财务矩阵统一处理；具体字段与可见时点沿用 R714/R661A 冻结面板。
- 方向：`low`；raw 排名，不做 residual、不做 blend、不做状态门控。
- 权重：`0.05`；缺失保持 null，不填零；缺失时保留 R714 对照分。
- 对照：R714 `static13_cq`（R659A p10/c3，宏观/EP 关闭，13 核心等权 + 现金质量残差 0.25）。
- 执行：最多 10 仓、行业最多 3 个新候选、前 20、最长持有 60 交易日、止损 −12%、无追踪止损、等权、次日开盘 `open_t+1`、无杠杆、`max_exposure_pct=1.0`。
- 窗口：f1 2022-05-05..2022-12-31；f2 2023 全年；f3 2024 全年；train 2022-05-05..2024-12-31；validation 2025-01-01..2025-10-13；recent 2025-10-14..2026-11-05；full 2022-05-05..2026-11-05。
- 成本：2x 主口径；3x 压力确认；5x 仅披露。

## 选择与停止规则

- 训练选择只看 train：f1/f2/f3 平均增量年化超额 >0 且三折复合增量收益 >0，才 `selection_eligible`。增量 Sharpe、MDD、单月、单折亏损、recent、5x 均为披露项，不作机械否决。
- 训练入选后只做一次 validation 确认：validation 绝对超额 >0 且候选减对照 >0；否则 `train_selected_validation_unconfirmed`，关闭该 variant；不得用 recent/full 回选。
- full 风险—收益复核：full 2x 与 3x 相对对照年化超额均须 >0；若 full Calmar < 对照 Calmar 且 full 2x 年化超额 <2.0%，记 `no_risk_compensation` 并关闭；年化超额 ≥2.0% 时允许作为高收益/高回撤折中保留复核，不因 MDD 单独淘汰。
- 同族停止：失败后不测试 roe_latest 的 0.05→0.10、方向翻转、residual、blend、状态门控或其他 ROE/价值同轴变体；只有新的经济字段或新机制才重新预注册。

## 预注册与验收

- 研究类型：`diagnostic_simulation`；24 条正式路径（候选与对照各 12 条，覆盖 2x/3x/5x 与七个窗口）；全部走共享 `run_with_evidence()`、证据 guard、manifest/SHA、运行时绑定。
- 必须报告：覆盖、训练三折增量、validation 确认、full 2x/3x 收益/回撤/Calmar/Sharpe、盈亏比、利润因子、换手/仓位、标准验证回执、因子处置。
- 不联网、不采集、不做定时任务、不加杠杆、不做空、不激活组合、不生成订单；固定 283 股、截止 2026-11-05，披露幸存者偏差。
