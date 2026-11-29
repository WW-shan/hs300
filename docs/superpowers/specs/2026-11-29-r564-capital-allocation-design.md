# R564 资本回报 × 供给纪律 × 股东增持设计

## 研究问题

在项目 R526 每日 PIT HS300 成分、项目 enriched 行情和项目 `ext_data/alt_hs300` 缓存下，资本回报、股权供给纪律和重要股东增持是否能为 stable7 提供稳定的横截面增量信息？三者的加法组合和交互组合是否优于单腿，而不是只在某一周期或某一段行情偶然占优？

## 与既有研究的关系

R547 已筛查财务质量、行业景气、分析师/基金/前十大股东复合；R560B/R560C/R560F 拒绝预期质量、事件漂移和事件确认；R561B 拒绝股息现金安全；R562 拒绝行业相对预期状态；R563 拒绝龙虎榜机构净买入、回购和低基金拥挤。R564 不重复这些候选，而是把此前未作为组合验证的“资本回报、股权供给、重要股东净增持”放在同一因子集里，并显式保留单腿控制。

## 数据与 PIT 约束

- 股票池：`r526_unified_pit_bundle_window/daily_snapshots.parquet` 的每日 HS300 成分，禁止固定当前池。
- 行情：项目 `data/kline_daily_enriched`，前向收益只由项目复权收盘价计算。
- 扩展数据：项目 `data/ext_data/alt_hs300/timeseries`，不使用临时外部数据。
- stable7：沿用 R547 的冻结参数和日度 rank-percentile 复合。
- 缺失值保持空值，不静默填零；事件字段的零填充必须与真实非零事件发生率分开披露。
- 行业和市值中性化只作为稳健性披露，不作为选择门槛。

## 数据可行性（仅覆盖，不计算 IC）

在 `2022-05-05` 至 `2026-11-05` 的项目 PIT 面板上：

| 字段 | 非空覆盖 | 非零/非空 | 角色 |
| --- | ---: | ---: | --- |
| `ext_alt_hs300_dividend_growth_ttm` | 89.91% | 90.16% | 资本回报腿 |
| `ext_alt_hs300_repurchase_event_60d` | 99.99% | 4.16% | 资本回报腿 |
| `ext_alt_hs300_dividend_initiation_flag` | 95.70% | 9.02% | 资本回报腿 |
| `ext_alt_hs300_equity_supply_ratio_180d_low` | 99.99% | 14.30% | 供给纪律腿 |
| `ext_alt_hs300_net_financing_4q_low` | 99.58% | 100.00% | 供给纪律腿 |
| `ext_alt_hs300_holder_net_buy_ratio_90d` | 99.99% | 14.79% | 股东增持腿 |
| `ext_alt_hs300_holder_net_buy_count_90d` | 99.99% | 15.17% | 股东增持腿 |
| `ext_alt_hs300_block_trade_ratio_20d_low` | 73.48% | 9.36% | 仅控制项，不进入正式候选 |

覆盖只说明数据可得性，不说明因子有效性。`block_trade_ratio_20d_low` 的结构性覆盖低于 75%，因此不进入正式候选，只作为诊断控制保留。

## 冻结候选

### 1. `cf_r564_capital_return`

- `ext_alt_hs300_dividend_growth_ttm` 权重 0.45，方向高好。
- `ext_alt_hs300_repurchase_event_60d` 权重 0.35，方向高好。
- `ext_alt_hs300_dividend_initiation_flag` 权重 0.20，方向高好。
- 三腿分别做每日 rank-percentile；任一腿为空则组合为空，不用剩余腿替代。

### 2. `cf_r564_supply_discipline`

- `ext_alt_hs300_equity_supply_ratio_180d_low` 权重 0.55，方向高好。
- `ext_alt_hs300_net_financing_4q_low` 权重 0.45，方向高好。
- 两腿分别做每日 rank-percentile；任一腿为空则组合为空。

### 3. `cf_r564_shareholder_alignment`

- `ext_alt_hs300_holder_net_buy_ratio_90d` 权重 0.60，方向高好。
- `ext_alt_hs300_holder_net_buy_count_90d` 权重 0.40，方向高好。
- 两腿分别做每日 rank-percentile；任一腿为空则组合为空。

### 4. `cf_r564_capital_allocation_additive`

- 资本回报 `0.40`、供给纪律 `0.35`、股东增持 `0.25` 的冻结加法组合。
- 三条腿都做每日 rank-percentile；任一腿为空则组合为空。

### 5. `cf_r564_capital_allocation_interaction`

- 资本回报每日 rank-percentile × 供给纪律每日 rank-percentile。
- 任一边为空则交互为空，不做加法替代。
- 交互必须同时在 60 日训练和验证上优于资本回报、供给纪律和加法组合，否则拒绝。

## 控制

- `cf_r564_dividend_growth_control`
- `cf_r564_repurchase_control`
- `cf_r564_dividend_initiation_control`
- `cf_r564_equity_supply_control`
- `cf_r564_net_financing_control`
- `cf_r564_holder_alignment_control`
- `cf_r564_block_trade_control`

控制可以进入结果表，但永远不能成为 finalist。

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
- 加法组合必须在 60 日训练和验证上优于三个单腿。
- 乘法交互必须在 60 日训练和验证上优于资本回报、供给纪律和加法组合。
- 行业和市值中性化只作稳健性披露，不额外增加选择门槛。
- 5x 成本只作警告，不能单独否决统计因子。

## 盲测状态

本轮只做了字段覆盖和非零事件率诊断，没有计算任何候选 IC。预注册前未观察因子收益或 IC；冻结后的正式运行属于未污染统计确认。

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
- 输入哈希、覆盖诊断、双周期门槛和负知识。
- conformance、contract、hygiene 与资产台账更新。
