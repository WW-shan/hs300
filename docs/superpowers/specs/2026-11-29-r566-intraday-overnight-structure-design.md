# R566 隔夜/日内收益分解 × 量价确认设计

## 研究问题

在项目 R526 每日 PIT HS300 成分、PIT 行业和项目 enriched 行情下，隔夜收益持续性、日内收益反转、OBV 量能趋势和量价相关性是否能为 stable7 提供稳定的横截面增量信息？由这些交易结构信号构成的加法与交互组合，是否优于单腿控制而不是只在训练期偶然有效？

## 与既有研究的关系

R547 已筛查全市场财务、行业景气、分析师/基金/前十大股东复合；R548 做多周期增量确认；R560B/R560C/R560F 处理预期质量、事件漂移和事件确认；R561B 处理股息现金安全；R562/R563/R564B/R565 分别拒绝行业相对预期状态、资金确认、资本配置和行业内基本面。R566 不改写这些结果，而是转向此前尚未按本轮协议单独确认的 **日内/隔夜收益分解和量价确认**。

## 盲测状态披露

预注册冻结之前只观察字段覆盖、有效横截面和历史分区，不计算任何候选 IC、收益或分组表现。冻结后的运行称为协议确认；如果以后回看并观察到预冻结 IC，必须在后续研究中披露，不能把本次结果包装成未污染 holdout。

## 数据与 PIT 约束

- 股票池：`r526_unified_pit_bundle_window/daily_snapshots.parquet` 的每日 HS300 成分，禁止固定当前池。
- 行业：`r526_unified_pit_bundle_window/industry_history.parquet` 的 PIT 行业，用于中性化稳健性披露。
- 行情：项目 `data/kline_daily_enriched`，前向收益只由项目复权收盘价计算。
- 因子：通过项目 `research_r530` 的项目评价器和 `research_r547` 的 stable7 链路物化；不把虚拟字段当成 enriched Parquet 的持久列。
- stable7：沿用 R547 的冻结参数和日度 rank-percentile 复合。
- 缺失值保持空值，不静默填零；滚动窗口默认要求完整历史，不做短历史补齐。

## 数据可行性（仅覆盖，不计算 IC）

在 `2022-05-05` 至 `2026-11-05` 的项目 PIT 面板上，先运行仅覆盖率的诊断，检查以下族的最小历史、非空覆盖、有效日期和每日最小横截面：

- `overnight_return`，参数 20/60
- `intraday_return`，参数 20/60
- `obv_trend`，参数 20/60
- `volume_price_corr`，参数 20/60
- `up_day_ratio`，参数 20/60
- `max_return`，参数 20/60
- `return_skew`，参数 20/60

覆盖只说明数据可得性，不说明因子有效性。若单腿覆盖不足 75%，不得通过放宽滚动窗口、填充缺失或缩短历史来救活同一构造。

## 冻结候选

### 1. `cf_r566_overnight_persistence`

- 20/60 日隔夜收益，方向高好。
- 60 日为主选，20 日确认；训练和验证都必须满足增量门槛。
- 单腿控制为 `cf_r566_overnight_control`。

### 2. `cf_r566_intraday_reversal`

- 20/60 日日内收益，方向低好。
- 60 日为主选，20 日确认；训练和验证都必须满足增量门槛。
- 单腿控制为 `cf_r566_intraday_control`。

### 3. `cf_r566_volume_price_confirmation`

- 20/60 日 OBV 趋势 `0.60` + 量价相关 `0.40`，两者都要求有效。
- 方向均为高好；60 日为主选，20 日确认。
- 单腿控制为 `cf_r566_obv_control` 和 `cf_r566_volume_price_corr_control`。

### 4. `cf_r566_return_structure_additive`

- 隔夜持续性 `0.35` + 日内反转 `0.30` + 量价确认 `0.35` 的冻结加法组合。
- 三条腿都做每日 rank-percentile；任一腿为空则组合为空，不用剩余腿替代。
- 必须在 60 日训练和验证上优于三个单腿和量价确认。

### 5. `cf_r566_overnight_confirmation_interaction`

- 隔夜持续性 rank-percentile × 量价确认 rank-percentile。
- 任一边为空则交互为空，不做加法替代。
- 必须在 60 日训练和验证上优于隔夜单腿、量价确认和加法组合。

## 控制

- `cf_r566_overnight_control`
- `cf_r566_intraday_control`
- `cf_r566_obv_control`
- `cf_r566_volume_price_corr_control`
- `cf_r566_up_day_control`
- `cf_r566_max_return_control`
- `cf_r566_return_skew_control`

控制可以进入结果表，但永远不能成为 finalist。

## 样本与评估

- 训练：2022-05-05 至 2024-12-31。
- 验证：2025-01-01 至 2025-10-13。
- 近期诊断：2025-10-14 至 2026-11-05，仅披露，不参与选择。
- 周期：20 日和 60 日，60 日为主选，20 日确认。
- 基线：R547 stable7 日度 rank-percentile 复合。
- 增量检验：20% 候选加入 stable7 的日度 IC 差值，Newey-West 滞后等于周期。
- 中性化：输出行业、市值、行业+市值中性化 IC 作为稳健性披露；选择仍以项目冻结的候选增量检验为准。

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
- 加法组合必须在 60 日训练和验证上优于其三个单腿。
- 乘法交互必须在 60 日训练和验证上优于隔夜单腿、量价确认和加法组合。
- 行业和市值中性化只作稳健性披露，不额外增加选择门槛。
- 5x 成本只作警告，不能单独否决统计因子；2x 为基线，3x 为压力。

## 成本与风险声明

- 无杠杆，最大暴露 100%。
- 本研究的结论仅用于统计因子筛选，不生成组合收益结论、订单、纸面目标或生产启用。
- 候选定义保持 `draft`，不发布 active version。
- 任何失败都写入负知识，不换阈值重跑同一构造。

## 可复现产物

- 冻结预注册 JSON 与 sidecar。
- 结果 JSON、Markdown 与 sidecar。
- ResearchResultEnvelope、ResearchLedger 绑定。
- 候选定义与 sidecar。
- 输入哈希、覆盖诊断、双周期门槛、构造优势检查和负知识。
- conformance、contract、hygiene 与资产台账更新。
