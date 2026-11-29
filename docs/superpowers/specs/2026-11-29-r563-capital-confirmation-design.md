# R563 资金确认 × 持仓拥挤事件设计

## 研究问题

在项目 R526 每日 PIT HS300 成分、项目 enriched 行情和项目 `ext_data/alt_hs300` 缓存下，机构龙虎榜净买入、回购事件和低基金持仓拥挤度是否能为 stable7 提供稳定的横截面增量信息？资金确认信号与低基金拥挤度的加法、乘法组合是否优于单腿，而不是只在某一周期或某一段行情偶然占优？

## 与既有研究的关系

R547 已筛查财务、情绪和行业复合，R560B、R561B、R562 分别拒绝预期质量、股息现金安全和行业相对预期状态构造。R563 不改写这些结果，而是转向此前尚未按本轮协议确认的资金确认、回购和基金持仓拥挤事件，并保留单腿控制。

## 盲测状态披露

预注册冻结之前已经观察过以下探索性 IC：

- `lhb_inst_net_buy_event`，20 日：train `0.021472`、validation `0.008421`、recent `0.008335`，主要失败项为 FDR。
- `repurchase_holding`，10 日：train `0.029953`、validation `0.004194`、recent `0.002144`，主要失败项为 FDR。

因此 R563 不是原始盲测，也不是未污染 holdout；冻结后的运行只能称为“已披露预冻结暴露条件下的协议确认”。该披露必须在预注册、结果 JSON 和 Markdown 中保持一致。

## 数据与 PIT 约束

- 股票池：`r526_unified_pit_bundle_window/daily_snapshots.parquet` 的每日 HS300 成分，禁止固定当前池。
- 行业：`r526_unified_pit_bundle_window/industry_history.parquet` 的 PIT 行业，仅用于中性化稳健性披露。
- 行情：项目 `data/kline_daily_enriched`，前向收益只由项目复权收盘价计算。
- 扩展数据：项目 `data/ext_data/alt_hs300/timeseries`，不使用临时外部数据。
- stable7：沿用 R547 的冻结参数和日度 rank-percentile 复合。
- 缺失值保持空值，不静默填零；事件字段的零填充必须与真实非零事件发生率分开披露。

## 扩展字段审计

字段在项目扩展缓存中均为日度分区：

- `ext_alt_hs300_lhb_inst_net_buy_ratio_20d`
- `ext_alt_hs300_repurchase_event_60d`
- `ext_alt_hs300_fund_holding_ratio_low`
- `ext_alt_hs300_fund_count_low`
- `ext_alt_hs300_lhb_event_count_20d_low`

当前审计结果：`lhb_inst_net_buy_ratio_20d` 和 `repurchase_event_60d` 字段非空覆盖约 100%，但分别只有约 3.32% 和 4.16% 的行是非零事件；这不是完整事件覆盖，而是零填充后的字段覆盖。基金持仓字段非空覆盖约 62%，不能把缺失当作“低拥挤”。结果必须分别输出字段非空覆盖率、真实非零事件率和有效横截面数量。

## 冻结候选

### 1. `cf_r563_lhb_institutional_net_buy`

- 使用 `ext_alt_hs300_lhb_inst_net_buy_ratio_20d`。
- 方向为高好；每日横截面 rank-percentile。
- 缺失保持为空。

### 2. `cf_r563_repurchase_event`

- 使用 `ext_alt_hs300_repurchase_event_60d`。
- 方向为高好；每日横截面 rank-percentile。
- 缺失保持为空。

### 3. `cf_r563_capital_confirmation_additive`

- 龙虎榜机构净买、回购和低基金拥挤度的冻结加法组合。
- 权重：龙虎榜机构净买 `0.40`、回购 `0.35`、低基金拥挤度 `0.25`。
- 三腿分别做每日 rank-percentile；任一腿为空则组合为空，不用剩余腿替代。
- 该构造包含基金腿，因此预计覆盖率受基金字段约 62% 的约束；若低于 75% 门槛必须如实拒绝。

### 4. `cf_r563_capital_confirmation_interaction`

- 资金确认核心：龙虎榜机构净买 `0.55` + 回购 `0.45`，两腿均需有效。
- 交互分数：资金确认核心的日度 rank-percentile × 低基金拥挤度的日度 rank-percentile。
- 任一边为空则交互为空，不做加法替代。
- 交互必须同时优于资金确认核心和加法组合，否则该构造被拒。

## 控制

- `cf_r563_low_fund_crowding_control`：仅低基金拥挤度，用于判断基金腿本身是否有效。
- `cf_r563_lhb_event_count_control`：仅 `lhb_event_count_20d_low`，用于判断龙虎榜“少上榜”是否只是事件数效应。
- 控制可以进入结果表，但永远不能成为 finalist。

## 样本与评估

- 训练：2022-05-05 至 2024-12-31。
- 验证：2025-01-01 至 2025-10-13。
- 近期诊断：2025-10-14 至 2026-11-05，仅披露，不参与选择。
- 周期：20 日和 60 日，60 日为主选，20 日确认。
- 基线：R547 stable7 日度 rank-percentile 复合。
- 增量检验：20% 候选加入 stable7 的日度 IC 差值，Newey-West 滞后等于周期。

## 门槛

- 覆盖率 ≥ 0.75。
- 有效横截面日期 ≥ 500。
- 每日最少 30 只有效股票。
- 训练 IC ≥ 0.005。
- 验证 IC > 0。
- 增量训练 IC > 0。
- 增量 Newey-West `p ≤ 0.20`。
- 全部正式候选/周期试验的 BH-FDR `q ≤ 0.20`。
- 与 stable7 的平均绝对相关 ≤ 0.85。
- 近期数据只作诊断，不能改变选择。
- 加法组合必须在训练和验证上优于其最弱单腿。
- 乘法交互必须在训练和验证上优于资金确认核心和加法组合。
- 行业和市值中性化只作稳健性披露，不额外增加选择门槛。
- 5x 成本只作警告，不能单独否决统计因子。

## 成本与风险声明

- 2x 成本为基线，3x 为压力诊断，5x 只警告。
- 无杠杆，最大暴露 100%。
- 本研究的结论仅用于统计因子筛选，不生成组合收益结论、订单、纸面目标或生产启用。
- 候选定义保持 `draft`，不发布 active version。
- 任何失败都写入负知识，不换阈值重跑同一构造。

## 可复现产物

- 冻结预注册 JSON 与 sidecar。
- 结果 JSON、Markdown 与 sidecar。
- ResearchResultEnvelope、ResearchLedger 绑定。
- 候选定义与 sidecar。
- 输入哈希、事件诊断、覆盖诊断、双周期门槛和负知识。
- conformance、contract、hygiene 与资产台账更新。
