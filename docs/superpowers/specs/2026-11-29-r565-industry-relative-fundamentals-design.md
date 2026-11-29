# R565 行业内相对价值 × 成长 × 质量设计

## 研究问题

在项目 R526 每日 PIT HS300 成分、PIT 行业、项目 enriched 行情和本地财务快照下，行业内的相对估值、增长和质量是否能为 stable7 提供稳定的横截面增量信息？价值、成长、质量三条腿的加法组合和交互组合是否优于单腿？

## 与既有研究的关系

R547 已筛查全市场财务质量、行业景气、分析师/基金/前十大股东复合；R548 做了多周期增量确认；R560B/R560C/R560F 处理预期质量、事件漂移和事件确认；R561B 处理股息现金安全；R562/R563/R564B 分别处理行业相对预期、资金确认和资本配置。R565 的新意是把 **行业内的相对排序** 作为因子本体，而不是把行业暴露作为事后中性化；估值、成长和质量都在同一行业内比较。

## 数据与 PIT 约束

- 股票池：`r526_unified_pit_bundle_window/daily_snapshots.parquet` 的每日 HS300 成分，禁止固定当前池。
- 行业：`r526_unified_pit_bundle_window/industry_history.parquet` 的 PIT 行业。
- 行情：项目 `data/kline_daily_enriched`，前向收益只由项目复权收盘价计算。
- 财务：项目 `data/financials/*/part.parquet`，通过 `load_fundamental_snapshot` 和 `attach_fundamental_factors` 的法定披露日/T+1 规则接入。
- stable7：沿用 R547 的冻结参数和日度 rank-percentile 复合。
- 缺失值保持空值；行业内有效股票少于 5 只时该因子为空，不用全市场排序替代。

## 数据可行性（仅覆盖，不计算 IC）

在 `2022-05-05` 至 `2026-11-05` 的项目 PIT 面板上：

| 字段 | 非空覆盖 | 角色 |
| --- | ---: | --- |
| `pb_latest` | 100.00% | 行业内价值/估值 |
| `ocf_debt` | 100.00% | 价值安全腿 |
| `debt_ratio_latest` | 100.00% | 杠杆反向腿 |
| `revenue_yoy_latest` | 100.00% | 成长腿 |
| `net_income_yoy_latest` | 100.00% | 成长腿 |
| `gross_margin_latest` | 82.10% | 成长质量腿 |
| `roe_latest` | 100.00% | 质量腿 |
| `ocf_ni` | 94.30% | 质量腿 |

覆盖只说明数据可得性，不说明因子有效性。财务字段使用项目法定披露截止日 fallback 和 T+1 生效，不把原始公告日期直接当历史可知时间。

## 冻结候选

### 1. `cf_r565_industry_value`

- `pb_latest` 行业内 rank-percentile，方向低好，权重 0.45。
- `ocf_debt` 行业内 rank-percentile，方向高好，权重 0.35。
- `debt_ratio_latest` 行业内 rank-percentile，方向低好，权重 0.20。
- 三腿都要求行业内有效；任一腿为空则组合为空。

### 2. `cf_r565_industry_growth`

- `revenue_yoy_latest` 行业内 rank-percentile，方向高好，权重 0.35。
- `net_income_yoy_latest` 行业内 rank-percentile，方向高好，权重 0.35。
- `gross_margin_latest` 行业内 rank-percentile，方向高好，权重 0.30。
- 三腿都要求行业内有效；任一腿为空则组合为空。

### 3. `cf_r565_industry_quality`

- `roe_latest` 行业内 rank-percentile，方向高好，权重 0.40。
- `ocf_ni` 行业内 rank-percentile，方向高好，权重 0.35。
- `debt_ratio_latest` 行业内 rank-percentile，方向低好，权重 0.25。
- 三腿都要求行业内有效；任一腿为空则组合为空。

### 4. `cf_r565_industry_fundamental_additive`

- 行业价值 `0.35`、行业成长 `0.35`、行业质量 `0.30` 的冻结加法组合。
- 三条腿都做行业内 rank-percentile；任一腿为空则组合为空。

### 5. `cf_r565_industry_value_quality_interaction`

- 行业价值每日 rank-percentile × 行业质量每日 rank-percentile。
- 任一边为空则交互为空，不做加法替代。
- 交互必须同时在 60 日训练和验证上优于行业价值和行业质量，否则拒绝。

## 控制

- `cf_r565_pb_control`
- `cf_r565_ocf_debt_control`
- `cf_r565_debt_control`
- `cf_r565_revenue_growth_control`
- `cf_r565_net_income_growth_control`
- `cf_r565_gross_margin_control`
- `cf_r565_roe_control`
- `cf_r565_ocf_ni_control`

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
- 乘法交互必须在 60 日训练和验证上优于行业价值、行业质量和加法组合。
- 行业中性和规模中性化只作稳健性披露，不额外增加选择门槛。
- 5x 成本只作警告，不能单独否决统计因子。

## 盲测状态

本轮只做字段覆盖诊断，不计算任何候选 IC。预注册前未观察因子收益或 IC；冻结后的正式运行属于未污染统计确认。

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
