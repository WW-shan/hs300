# R675 VWAP 过热反向固定候选计划（设计）

## 背景

R662–R674 已排除 margin/industry/inventory、volume/beta/holder、price-delay/
core-earnings/payables、revenue growth、score-weight 和 no-stop 等轴。下一步不从
R661A state 候选中批量捞因子，只检验已有 train-only 统计线索能否转化为组合收益：
`vwap_bias` 的 `direction=low` 固定 0.05 raw 倾斜，用来表达“避免短期价格过度延伸”。

R661A 的 train partial NW t 为 `2.277486`，full/validation/recent 约
`3.7230/4.5666/1.3833`，full coverage `1.0`、baseline corr `0.052`。它是 weak
diagnostic，且与 `cf_price_position` 同轴；本计划不承诺独立新 alpha。

## 固定实验

- 基线：R659A/K7 cash-quality 0.25、equal p10/c3、top20、industry cap3、hold60、
  stop -0.12、trailing none、open_t+1、2x/3x/5x、固定 283 current pool。
- 候选：`vwap_bias low raw 0.05`；非负暴露预算，`direction=low` 由评分方向表达，
  不做空、不杠杆、不使用真实负权重。
- 控制：复用 R673 equal 的 12 条已保存 manifest，做 12 条确定性非证据 replay。
- 候选：新增 12 条正式 run（F1/F2/F3 2x；full 2x/3x/5x；train/validation/recent
  2x/3x）。不新增窗口、成本档或权重/残差/blend/状态网格。
- 只用截至 `2026-11-05` 的本地历史数据；不联网、不采集、不创建定时任务。

## 选择与报告

train F1/F2/F3 2x 候选减控制的平均增量年化超额 >0 且三折复合增量收益 >0 才允许
winner；缺失/NaN/Inf/bool 不填零。MDD、Sharpe、集中度、bootstrap、单月/单窗表现
只披露，不作单独否决。validation 只确认选中候选绝对超额和增量同时 >0；recent
只披露。无 winner 停止 vwap_bias 轴，不扩 high、0.10、残差、blend 或状态后缀。
完整风险画像和所有限制按 `docs/research-standard.md` 执行。

## 停止线

若候选 train 无正增量，记录负知识并关闭该轴；若 validation 确认，也只允许后续
独立历史确认或机制归因，不直接 active/生产/订单/纸面目标。
