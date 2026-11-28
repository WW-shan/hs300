# R562 行业内预期修正 × 现金安全 × T-1 市场状态设计

## 研究问题

在项目 R526 每日 HS300 成分和 PIT 行业历史下，行业内相对分析师预期修正与现金质量安全组合，是否比全市场静态预期信号提供稳定的 stable7 增量信息？进一步地，把前一交易日的市场状态用于两腿权重，是否能同时优于静态加法和乘法交互，而不是只在某一段行情里偶然占优？

## 与既有研究的关系

R560B 已测试全市场分析师预期复合、现金质量安全复合、静态加法和乘法交互，结果被拒。R561B 已测试股息与现金安全，也被拒。R562 不复用这些被拒构造的原假设，而是冻结一个新的、行业相对的预期腿，并显式检验行业排名是否优于全市场排名，以及 T-1 市场状态是否带来可复现的条件化收益。

## 盲测状态披露

在本预注册冻结之前，已经做过一次探索性的 20/60 日 IC 检查。因此本轮不是原始盲测，也不是未被污染的独立 holdout；冻结后的正式运行只能称为“在已披露预冻结暴露前提下进行的协议确认”。该披露必须在预注册、结果 JSON 和结果 Markdown 中保持一致，不能事后删除或改写成完全盲测。

## 数据与 PIT 约束

- 股票池：`r526_unified_pit_bundle_window/daily_snapshots.parquet` 的每日 HS300 成分，禁止固定池。
- 行业：`r526_unified_pit_bundle_window/industry_history.parquet` 的 `industry_pit`，按生效日 as-of 映射，禁止当前静态行业。
- 行情：项目 `data/kline_daily_enriched`。
- 财务：项目 `data/financials/{metrics,income,balance_sheet,cash_flow}`，严格公告日门控，公告后 T+1 才可用。
- 分析师预期：项目 `data/ext_data/alt_hs300/timeseries`，`ext_alt_hs300_analyst_rating_change_20d` 与 `ext_alt_hs300_analyst_rating_score_20d`。
- 市场状态：`data/regime_history/part.parquet` 的 `state`，只使用前一交易日，禁止同日回填。
- 缺失值保持空值，不静默填零；行业不足 3 只时回退全市场分位，并披露回退比例。

## 冻结候选

### 1. `cf_r562_industry_relative_expectation`

- 预期变化分位：每日横截面 `ext_alt_hs300_analyst_rating_change_20d` 的百分位。
- 预期水平分位：每日横截面 `ext_alt_hs300_analyst_rating_score_20d` 的百分位。
- 默认在 PIT 行业内分别对两腿排序，行业内至少 3 只有效股票；不足 3 只时，该行改用当日全市场分位。
- 综合分数：`0.65 × 行业内相对评级变化百分位 + 0.35 × 行业内相对评级水平百分位`。
- 任一腿为空则候选为空，不填零。
- 输出 `industry_rank_ratio`、`market_fallback_ratio` 和有效行业组数。

### 2. `cf_r562_expectation_cash_interaction`

- 预期信号：上述行业相对预期分数的日度百分位。
- 现金安全：沿用 R560B 的现金质量安全复合，但作为独立冻结输入，不在本轮重新调权重。
- 交互分数：`expectation_pct × cash_safety_pct`。
- 任一边为空则交互为空，不做加法替代。

### 3. `cf_r562_regime_adaptive_expectation_cash`

- 状态来自前一交易日 `state`，按项目 `three_level_regime` 归并为 strong / range / weak。
- `strong`（含 `lean_strong`）：`0.75 × expectation_pct + 0.25 × cash_safety_pct`。
- `range`：`0.60 × expectation_pct + 0.40 × cash_safety_pct`。
- `weak`（含 `lean_weak`）：`0.35 × expectation_pct + 0.65 × cash_safety_pct`。
- 任一边为空则为空；不按状态截断日期，不用同日状态，不按近期结果改权重。

## 样本与评估

- 训练：2022-05-05 至 2024-12-31。
- 验证：2025-01-01 至 2025-10-13。
- 近期诊断：2025-10-14 至 2026-11-05，仅披露，不参与选择。
- 周期：20 日和 60 日，60 日为主选，20 日确认。
- 基线：R547 stable7 日度 rank-percentile 复合。
- 增量检验：20% 候选加入 stable7 的日度 IC 差值，Newey-West 滞后等于周期。

## 门槛

### 通用门槛

- 覆盖率 ≥ 0.75。
- 有效横截面日期 ≥ 500。
- 每日最少 30 只有效股票。
- 训练 IC ≥ 0.005。
- 验证 IC > 0。
- 增量训练 IC > 0。
- 增量 Newey-West p ≤ 0.20。
- 全部候选/周期试验的 BH-FDR q ≤ 0.20。
- 与 stable7 的平均绝对相关 ≤ 0.85。
- 近期数据只作诊断，不能改变选择。
- 预冻结探索性 IC 暴露必须显式披露；披露不改变门槛，但限制结论强度。

### 构造特定门槛

- 行业相对预期必须在训练和验证上都优于同一预期腿的全市场排名，否则行业相对构造被拒。
- 乘法交互必须在训练和验证上都优于纯预期腿，否则交互被拒。
- 状态自适应必须在训练和验证上都优于静态加法，且必须优于乘法交互，否则状态自适应被拒。
- 失败后记录负知识，不换阈值重试同一构造。

## 成本与风险声明

- 2x 成本为基线，3x 为压力测试，5x 只警告，不单独否决统计因子筛选。
- 无杠杆，最大暴露不超过 100%。
- 本轮只做统计因子筛选，不生成订单、不创建 active version、不声称组合收益。
- GBM 与参数 Monte Carlo 均声明 `not_applicable`：本筛选用冻结公式、没有组合路径或参数搜索。

## 发布要求

- 规格、实现计划、冻结预注册及 sidecar。
- 三个候选 JSON 及 sidecar。
- runner SHA-256。
- 结果 JSON/Markdown 及 sidecar。
- ResearchLedger 绑定。
- 真实 `ResearchPreregistration` 与 `ResearchResultEnvelope` 校验。
- 资产台账、合同/一致性/卫生审计更新。
