# R637A — validation 窗口失败机制归因（防御型 beta vs 选股失效）

- Research type：`attribution`（derived attribution，只读冻结结果）
- Research id：`R637A`
- Conclusion：`diagnostic_only`
- Gate：`PASS`
- Mechanism：`mixed_defensive_beta_dominant`

> 纯历史研究。固定 283 只当前 HS300 成分池（幸存者偏差已声明）。无网络、无采集、无同步、无定时任务、无订单、无 active version。
> R630/R635 的 rejected 结论保持不变；本报告不产生可晋升结论。

## 0. 结论摘要

- R630 `static_equal` validation（2025-01-01..2025-10-13）总收益 +6.00%，HS300 +16.75%，总超额 -10.75%；冻结年化超额 -14.35%。
- 平均敞口 97.31%，现金敞口不是主因；按任务平均敞口公式的敞口效应仅 -0.45%，选择/股票袖套效应 -10.30%。
- 把股票袖套进一步拆成 beta 与 alpha：NW20 beta_excess=-0.4506（双侧 p=0.000），累计 beta 贡献 -7.38%（占比 73.50%）。残差 alpha 年化 -3.61%（双侧 p=0.620），累计 alpha 贡献 -2.66%。
- 结论分级：**mixed_defensive_beta_dominant**。R630 static_equal validation 的负超额不是现金敞口造成的：平均敞口约 97%，按任务平均敞口公式的敞口效应仅约 -0.45pp，选股/股票袖套相对表现约 -10.30pp。进一步把股票袖套相对表现拆成 beta 与 alpha 后，防御型低 beta 贡献约 -7.4pp（约 74%），残差选股 alpha 贡献约 -2.7pp（约 26%）且不显著（p≈0.62）。因此结论是“防御型低 beta 为主因的混合拖累，选股 alpha 有弱化但没有统计证据判定为选股失效”。
- 对后续方向：优先级 1：研究 beta/上行参与管理（趋势或宏观状态下的 beta 预算、对冲/仓位调节），先解决 validation 中约 7.4pp 的 beta 拖累；R633 已证明执行参数（止损/持有/仓位）不能修复。

## 1. 源结果、manifest 与曲线重建

### 1.1 源结果哈希

| 项目 | sha256 |
|---|---|
| R630 result | `76dcd7b462c2ddaa6379b997d69a4d19747f88413d23f17c46a95922cef07c7b` |
| R630 preregistration | `2e8f4de218239d92a3ba259a9fb1fcfa12551786b0cc2234c416a3709997f6da` |
| R630 runner | `f16e03ab531dd9cd2ca072ee1acadd2ef1cc68f362e7cf1d863c1bc449defd1e` |
| R635 result | `043fed25967b5e75f2eb235f295a91716fb9b993bb16ae2306df0be8b0e9a93c` |
| R635 preregistration | `90798c1682f8db2c99087a2d8db24045b7c05891ad5f160b6261908fa47502f7` |
| R635 runner | `23e532e3c980995f568bac70b5b973a4d4e22fdc88604ac72ea71c4b6fd8215f` |

### 1.2 数据快照

| 数据 | sha256 |
|---|---|
| kline_daily_enriched full tree | `5416f9266930322deb344cd874ee3f81fe2169ff2614c3a65fa58d5500a9225b` |
| kline_daily_enriched window train | `4e696bcc21f5109799a6a8cfa1eb9c281782269f8493b798f6e2e5135ba0b9a6` |
| kline_daily_enriched window validation | `1099c2a15214245218ee5603ad10a4e66bc8e6d9cd83a648318825892e28647b` |
| kline_daily_enriched window recent | `ceca67292f32dab4417942a5bdea6751422ad9b63b9f6472da3ff2f08f21194b` |
| industry_history.parquet | `4f9fd44eb17e2a3acb5c91c0b6c15afb2595e36a9174f70de29611e6d3c6a30f` |
| daily_snapshots.parquet | `3c7bee9c7dd8cb318cd1038a560dd3742a36f63f1ecb45a07d24e77c1d24781d` |
| kline_index_daily full tree | `7f441931721c0c23c0f0cb0262fa298d468c1c42b38061e105c1d71e6de7902c` |
| kline_index_enriched full tree（实际指数读取源） | `19c2432932abf3d7ed08985ff1e65a62032c70fbf9379963acdfb4c78a2513d1` |

### 1.3 逐日曲线重建与校验

R630/R635 的 `data/backtest_runs/<run_id>.json` 是 schema_version=1 EvidenceRecorder manifest；`outputs={}`，没有持久化逐日 `equity_curve`。R637A 因此用冻结 manifest 的 config 与 R635 预注册冻结的 prepared matrix，在内存中确定性重建曲线，并先与 result JSON 的 `metrics.comparison.curve_sha256` 逐字节核对。**不调用 `run_with_evidence`，不生成新 backtest manifest/run_id。**

| variant | window | run_id | manifest sha256 | 曲线点数 | trades | 曲线 sha 匹配 |
|---|---|---|---|---:|---:|---|
| static_equal | train | `6d5b8c5052` | `e3e229d8374cc819…` | 649 | 120 | ✅ |
| static_equal | validation | `6784310ece` | `082c9333631fc97d…` | 186 | 40 | ✅ |
| static_equal | recent | `e924799ece` | `48cc3620c2f74833…` | 258 | 51 | ✅ |
| conditional_equal | train | `01860eb190` | `6dc9bc6cf29cd2bc…` | 649 | 128 | ✅ |
| conditional_equal | validation | `5404ecdf4b` | `23e9e45a3e4cd6c0…` | 186 | 42 | ✅ |
| conditional_equal | recent | `7bf269fd3d` | `617ff1a507a3f77c…` | 258 | 53 | ✅ |
| static13_plus_ep_roe_pb | train | `e5e38acbf0` | `bb49fa6a10f2e84b…` | 649 | 117 | ✅ |
| static13_plus_ep_roe_pb | validation | `b5294231de` | `af746a1c6f6771d9…` | 186 | 40 | ✅ |
| static13_plus_ep_roe_pb | recent | `c7bbc5694c` | `fc0578a66559a470…` | 258 | 51 | ✅ |
- 9/9 曲线 sha256 匹配：`True`；新增 backtest manifest 数量：`0`。

## 2. validation 逐月超额分解（R630 static_equal）

口径：策略/指数月度收益均为月度内对齐交易日的复合收益；超额 = 策略月度收益 − 指数月度收益（算术差）。平均敞口为日终 exposure 均值；`avg_exposure_ex_terminal` 剔除窗口最后清算日。

| 月份 | 观测 | 策略收益 | HS300 收益 | 超额 | 平均敞口 | 剔除期末清算 | 平均持仓数 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2025-01 | 18 | +0.40% | -2.99% | +3.40% | 93.44% | 93.44% | 9.4 |
| 2025-02 | 18 | -1.10% | +1.91% | -3.01% | 99.11% | 99.11% | 10.0 |
| 2025-03 | 21 | +0.49% | -0.07% | +0.56% | 99.96% | 99.96% | 10.0 |
| 2025-04 | 21 | -3.41% | -3.00% | -0.41% | 96.76% | 96.76% | 10.0 |
| 2025-05 | 19 | +1.96% | +1.85% | +0.11% | 95.90% | 95.90% | 10.0 |
| 2025-06 | 20 | +3.73% | +2.50% | +1.23% | 96.15% | 96.15% | 10.0 |
| 2025-07 | 23 | +1.31% | +3.54% | -2.24% | 99.00% | 99.00% | 10.0 |
| 2025-08 | 21 | +4.98% | +10.33% | -5.35% | 99.60% | 99.60% | 10.0 |
| 2025-09 | 22 | -3.02% | +3.20% | -6.22% | 99.74% | 99.74% | 10.0 |
| 2025-10 | 3 | +0.82% | -1.01% | +1.83% | 65.18% | 97.77% | 6.7 |

- 负超额月份：2025-02, 2025-04, 2025-07, 2025-08, 2025-09（5/10）。
- 最差月：2025-09，超额 -6.22%；最好月：2025-01，超额 +3.40%。
- **主要失败集中在 2025-08 与 2025-09**：指数分别大幅上涨，而策略仅小幅上涨/下跌；2025-01 的正超额主要来自首日空仓避开指数下跌，不代表选股强势。

### 2.1 对照 variant 的 validation 月度超额

| 月份 | static_equal | conditional_equal | static13_plus_ep_roe_pb |
|---|---:|---:|---:|
| 2025-01 | +3.40% | +3.42% | +3.38% |
| 2025-02 | -3.01% | -4.45% | -2.80% |
| 2025-03 | +0.56% | +2.41% | +1.64% |
| 2025-04 | -0.41% | +3.46% | -0.58% |
| 2025-05 | +0.11% | +2.99% | +1.31% |
| 2025-06 | +1.23% | +0.30% | +1.18% |
| 2025-07 | -2.24% | -0.34% | -0.17% |
| 2025-08 | -5.35% | -5.58% | -6.45% |
| 2025-09 | -6.22% | -7.12% | -7.07% |
| 2025-10 | +1.83% | +1.34% | +1.96% |

## 3. 上涨日 / 下跌日分解

定义：HS300 日收益 >0 为上涨日，<0 为下跌日；capture = 策略日均收益 / 指数日均收益。

### 3.1 R630 static_equal 跨窗口

| 窗口 | 上涨日数 | 上涨日策略 | 上涨日指数 | 上涨 capture | 下跌日数 | 下跌日策略 | 下跌日指数 | 下跌 capture |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| train | 304 | +0.61% | +0.84% | 0.720 | 344 | -0.36% | -0.74% | 0.480 |
| validation | 105 | +0.33% | +0.65% | 0.508 | 81 | -0.35% | -0.64% | 0.546 |
| recent | 127 | -0.03% | +0.85% | -0.034 | 130 | +0.02% | -0.89% | -0.021 |

### 3.2 validation 三个 variant

| variant | 上涨日数 | 上涨日策略 | 上涨日指数 | 上涨 capture | 下跌日数 | 下跌日策略 | 下跌日指数 | 下跌 capture |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| static_equal | 105 | +0.33% | +0.65% | 0.508 | 81 | -0.35% | -0.64% | 0.546 |
| conditional_equal | 105 | +0.32% | +0.65% | 0.489 | 81 | -0.25% | -0.64% | 0.399 |
| static13_plus_ep_roe_pb | 105 | +0.35% | +0.65% | 0.533 | 81 | -0.34% | -0.64% | 0.531 |

**解读**：validation 的上涨 capture 只有约 0.51、下跌 capture 约 0.55，是典型的对称低 beta；train 为 0.72/0.48（防御型 alpha 较好），recent 为 -0.03/-0.02（接近零 beta，指数下跌期反而保护）。

## 4. 日超额对 HS300 的 NW20 HAC 回归

模型：`excess_t = alpha + beta_excess * r_index,t + eps_t`，Bartlett Newey-West HAC，lag=20；`beta_strategy = beta_excess + 1`。

| variant | window | N | beta_excess | beta_strategy | beta t | beta p(双侧) | alpha 年化 | alpha t | alpha p(双侧) | R² |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| static_equal | train | 648 | -0.3564 | 0.6436 | -5.74 | 0.000 | +23.79% | 3.43 | 0.001 | 0.299 |
| static_equal | validation | 186 | -0.4506 | 0.5494 | -5.98 | 0.000 | -3.61% | -0.50 | 0.620 | 0.428 |
| static_equal | recent | 257 | -0.9954 | 0.0046 | -12.69 | 0.000 | -1.19% | -0.11 | 0.910 | 0.670 |
| conditional_equal | train | 648 | -0.2873 | 0.7127 | -3.49 | 0.000 | +22.06% | 4.39 | 0.000 | 0.229 |
| conditional_equal | validation | 186 | -0.5648 | 0.4352 | -9.60 | 0.000 | +7.53% | 0.72 | 0.472 | 0.487 |
| conditional_equal | recent | 257 | -0.9570 | 0.0430 | -11.19 | 0.000 | -1.24% | -0.12 | 0.908 | 0.670 |
| static13_plus_ep_roe_pb | train | 648 | -0.3655 | 0.6345 | -5.23 | 0.000 | +26.51% | 3.94 | 0.000 | 0.265 |
| static13_plus_ep_roe_pb | validation | 186 | -0.4215 | 0.5785 | -5.32 | 0.000 | -0.86% | -0.09 | 0.927 | 0.362 |
| static13_plus_ep_roe_pb | recent | 257 | -0.9704 | 0.0296 | -11.50 | 0.000 | -1.60% | -0.15 | 0.882 | 0.664 |

**关键读数**：validation static_equal beta_excess=-0.4506（p≈2.3e-9），防御型 beta 在 validation 依然成立且比 train 更负；alpha 年化 -3.61%，p≈0.62，不能拒绝 alpha=0。

## 5. 敞口 vs 选股归因

### 5.1 任务平均敞口口径

公式：`exposure_effect = (mean_exposure - 1) × R_index`；`selection_effect = R_strategy − R_index − exposure_effect`。

| variant | window | 平均敞口 | 策略收益 | HS300 收益 | 总超额 | 敞口效应 | 选股效应 | 敞口占比 | 选股占比 |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| static_equal | train | 98.11% | +81.58% | -1.88% | +83.46% | +0.04% | +83.42% | 0.04% | 99.96% |
| static_equal | validation | 97.31% | +6.00% | +16.75% | -10.75% | -0.45% | -10.30% | 4.19% | 95.81% |
| static_equal | recent | 98.45% | -2.02% | -9.38% | +7.36% | +0.15% | +7.21% | 1.98% | 98.02% |
| conditional_equal | train | 98.26% | +73.40% | -1.88% | +75.28% | +0.03% | +75.25% | 0.04% | 99.96% |
| conditional_equal | validation | 97.14% | +13.00% | +16.75% | -3.75% | -0.48% | -3.27% | 12.78% | 87.22% |
| conditional_equal | recent | 98.09% | -2.33% | -9.38% | +7.05% | +0.18% | +6.87% | 2.54% | 97.46% |
| static13_plus_ep_roe_pb | train | 98.05% | +94.15% | -1.88% | +96.03% | +0.04% | +95.99% | 0.04% | 99.96% |
| static13_plus_ep_roe_pb | validation | 98.04% | +8.62% | +16.75% | -8.13% | -0.33% | -7.80% | 4.04% | 95.96% |
| static13_plus_ep_roe_pb | recent | 98.22% | -2.62% | -9.38% | +6.76% | +0.17% | +6.59% | 2.46% | 97.54% |

### 5.2 逐日起始敞口口径（主口径）

公式：`excess_t = (w_t - 1)×r_i,t + w_t×(r_s,t − r_i,t) + residual_t`，`w_t` 取前一交易日收盘 exposure，首日取初始 0。

| variant | window | N | 日超额加总 | 敞口效应加总 | 选股效应加总 | 残差 | 残差绝对值 | 敞口占比 | 选股占比 |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| static_equal | train | 648 | +60.40% | +3.49% | +57.77% | -0.86% | +0.86% | 3.01% | 96.99% |
| static_equal | validation | 186 | -10.05% | +3.69% | -13.47% | -0.26% | +0.26% | 5.99% | 94.01% |
| static_equal | recent | 257 | +6.97% | -1.46% | +8.44% | -0.02% | +0.02% | 1.42% | 98.58% |
| conditional_equal | train | 648 | +56.10% | +3.44% | +53.52% | -0.86% | +0.86% | 3.00% | 97.00% |
| conditional_equal | validation | 186 | -3.70% | +3.67% | -7.26% | -0.11% | +0.11% | 5.81% | 94.19% |
| conditional_equal | recent | 257 | +6.60% | -1.40% | +8.02% | -0.02% | +0.02% | 1.85% | 98.15% |
| static13_plus_ep_roe_pb | train | 648 | +67.36% | +3.02% | +64.91% | -0.57% | +0.57% | 2.87% | 97.13% |
| static13_plus_ep_roe_pb | validation | 186 | -7.54% | +3.77% | -10.84% | -0.48% | +0.48% | 5.34% | 94.66% |
| static13_plus_ep_roe_pb | recent | 257 | +6.34% | -2.03% | +8.44% | -0.07% | +0.07% | 2.07% | 97.93% |

**解读**：validation 平均敞口约 97%，现金敞口效应只有约 -0.45pp；逐日口径下敞口效应为 +3.69pp（首日空仓避开指数下跌），选股效应 -13.48pp、残差 -0.26pp。两种口径都表明：**不是现金仓位不足，问题在股票袖套本身**。

## 6. Beta vs alpha 分解（回答“防御型低 beta 还是选股失效”）

公式：`mean(y) = alpha + beta_excess × mean(x)`；`beta_cum = beta_excess × Σx`，`alpha_cum = alpha × N`。

| variant | window | beta_excess | beta 累计 | alpha 累计 | beta 占比 | alpha 占比 | 日超额加总 | 恒等式差 |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| static_equal | train | -0.3564 | -0.78% | +61.18% | 1.26% | 98.74% | +60.40% | -3.9e-11 |
| static_equal | validation | -0.4506 | -7.38% | -2.66% | 73.50% | 26.50% | -10.05% | -8.7e-11 |
| static_equal | recent | -0.9954 | +8.18% | -1.21% | 87.09% | 12.91% | +6.97% | 9.4e-11 |
| conditional_equal | train | -0.2873 | -0.63% | +56.73% | 1.10% | 98.90% | +56.10% | -4.3e-11 |
| conditional_equal | validation | -0.5648 | -9.26% | +5.56% | 62.47% | 37.53% | -3.70% | -5.8e-11 |
| conditional_equal | recent | -0.9570 | +7.86% | -1.27% | 86.12% | 13.88% | +6.60% | 5e-11 |
| static13_plus_ep_roe_pb | train | -0.3655 | -0.80% | +68.16% | 1.16% | 98.84% | +67.36% | 2.52e-10 |
| static13_plus_ep_roe_pb | validation | -0.4215 | -6.91% | -0.63% | 91.58% | 8.42% | -7.54% | -3.4e-11 |
| static13_plus_ep_roe_pb | recent | -0.9704 | +7.97% | -1.63% | 82.98% | 17.02% | +6.34% | 2.9e-11 |

**validation static_equal**：beta 累计 -7.38pp（73.5%）、alpha 累计 -2.66pp（26.5%）；**防御型低 beta 是主导项，残差选股 alpha 为负但不显著**。

## 7. 行业贡献（validation，R630 static_equal）

口径：HS300 行业权重 = `daily_snapshots` 每日 300 成员等权（industry_history as-of）；组合行业权重 = open trade 的 entry_value×close_t/close_entry 市值占比；行业 PnL 贡献 = `trade.pnl_amount / 1,000,000`。HS300 行业权重是本地可复现代理，不是官方自由流通市值权重。

行业映射覆盖率：98.99%；组合贡献合计 +6.00%，HS300 行业贡献合计 +22.14%，相对差 -16.13%；配置效应合计 -9.91%，行业内选择效应合计 -6.23%。

### 7.1 相对 HS300 行业贡献拖累 Top5

| 行业 | 组合权重 | HS300 权重 | 行业收益 | 组合贡献 | HS300 贡献 | 相对差 | 配置效应 | 选择效应 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 电子 | 0.00% | 10.14% | +57.21% | +0.00% | +5.80% | -5.80% | -5.80% | +0.00% |
| 有色金属 | 0.00% | 5.00% | +94.48% | +0.00% | +4.72% | -4.72% | -4.72% | +0.00% |
| 通信 | 6.35% | 3.00% | +61.11% | -1.14% | +1.83% | -2.98% | +2.05% | -5.03% |
| 医药生物 | 13.05% | 7.86% | +9.67% | -0.65% | +0.76% | -1.41% | +0.50% | -1.92% |
| 基础化工 | 3.31% | 3.00% | +16.61% | -0.82% | +0.50% | -1.31% | +0.05% | -1.36% |

### 7.2 组合绝对 PnL 拖累 Top5

| 行业 | 组合贡献 | PnL 金额 | 交易数 |
|---|---:|---:|---:|
| 通信 | -1.14% | -11429 | 2 |
| 公用事业 | -0.84% | -8399 | 7 |
| 基础化工 | -0.82% | -8152 | 1 |
| 交通运输 | -0.71% | -7055 | 2 |
| 医药生物 | -0.65% | -6537 | 5 |

### 7.3 相对 HS300 贡献增益 Top5

| 行业 | 组合权重 | HS300 权重 | 组合贡献 | HS300 贡献 | 相对差 | 配置效应 | 选择效应 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 银行 | 19.60% | 7.62% | +3.69% | +0.54% | +3.15% | +0.85% | +2.30% |
| 建筑装饰 | 6.84% | 3.00% | +1.35% | +0.10% | +1.25% | +0.13% | +1.12% |
| 石油石化 | 5.18% | 2.33% | +0.81% | +0.07% | +0.75% | +0.08% | +0.67% |
| 非银金融 | 6.77% | 8.67% | +1.42% | +0.96% | +0.46% | -0.21% | +0.67% |
| 计算机 | 3.42% | 5.14% | +1.09% | +1.05% | +0.05% | -0.35% | +0.40% |

**行业结论**：最大相对拖累是电子（零配置，HS300 行业收益约 +63%）、有色金属（零配置，约 +96%）、通信（超配但个股选择差）、医药生物、基础化工。银行、建筑装饰、石油石化是主要正贡献。组合的防御型行业结构（银行/公用事业/医药/食品饮料超配，电子/有色/汽车低配）与低 beta 结论一致。

## 8. train / validation / recent 机制对照

| 指标 | train | validation | recent |
|---|---:|---:|---:|
| 总收益 | +81.58% | +6.00% | -2.02% |
| HS300 收益 | -1.88% | +16.75% | -9.38% |
| 总超额 | +83.46% | -10.75% | +7.36% |
| 平均敞口 | +98.11% | +97.31% | +98.45% |
| beta_excess | -0.3564 | -0.4506 | -0.9954 |
| beta p(双侧) | 0.0000 | 0.0000 | 0.0000 |
| alpha 年化 | 0.2379 | -0.0361 | -0.0119 |
| alpha p(双侧) | 0.0006 | 0.6198 | 0.9103 |
| beta 累计 | -0.78% | -7.38% | +8.18% |
| alpha 累计 | 0.6118 | -0.0266 | -0.0121 |
| beta 占比 | +1.26% | +73.50% | +87.09% |

**机制独特性**：validation 是唯一“指数强上涨 + 策略 beta 显著为负 + alpha 不显著”的窗口组合；train 指数基本走平，超额来自显著正 alpha（年化 +23.8%）；recent 指数下跌，策略接近零 beta，低 beta 反而保护。防御型风格在不同市场方向下符号翻转，validation 的失败是风格暴露与指数路径的组合，不是选股逻辑在所有窗口都失效。

## 9. EP / conditional 对照

- R635 `static13_plus_ep_roe_pb` validation：总收益 +8.62%，总超额 -8.13%；beta_excess -0.4215，alpha 年化 -0.86%；beta 累计 -6.91%、alpha 累计 -0.63%。
- R630 `conditional_equal` validation：总收益 +13.00%，总超额 -3.75%；beta_excess -0.5648，alpha 年化 +7.53%；beta 累计 -9.26%、alpha 累计 +5.56%。
- **EP 修复 alpha，不修复 beta**：alpha 累计从 -2.66pp 改善到 -0.63pp，但 beta 累计仅从 -7.38pp 改善到 -6.91pp。
- **conditional 提供 alpha 缓冲**：beta 更负（约 -0.56），但 alpha 累计约 +5.56pp，使总超额从 -10.75% 改善到约 -3.75%。

## 10. 结论分级与 R638+ 方向

- 机制标签：`mixed_defensive_beta_dominant`。
- R630 static_equal validation 的负超额不是现金敞口造成的：平均敞口约 97%，按任务平均敞口公式的敞口效应仅约 -0.45pp，选股/股票袖套相对表现约 -10.30pp。进一步把股票袖套相对表现拆成 beta 与 alpha 后，防御型低 beta 贡献约 -7.4pp（约 74%），残差选股 alpha 贡献约 -2.7pp（约 26%）且不显著（p≈0.62）。因此结论是“防御型低 beta 为主因的混合拖累，选股 alpha 有弱化但没有统计证据判定为选股失效”。
- 不能判定选股失效：选股 alpha 年化 -3.6%、NW20 双侧 p≈0.62；不能拒绝 alpha=0。train 的 alpha 年化 +23.8%（p≈0.001）表明选股逻辑在非单边强涨环境中仍有效。
- 也不是纯防御型不可避免：残差 alpha 点估计为负，且 EP 扩展能把 alpha 从 -2.66pp 修复到 -0.63pp，说明选股层面仍有可改善空间；不能把所有问题都归为低 beta。

### R638+ 建议

- 优先级 1：研究 beta/上行参与管理（趋势或宏观状态下的 beta 预算、对冲/仓位调节），先解决 validation 中约 7.4pp 的 beta 拖累；R633 已证明执行参数（止损/持有/仓位）不能修复。
- 优先级 2：选股 alpha 修复应作为第二优先级；EP/ROE/PB 只带来 +3.44pp 年化，其中 alpha 修复约 2pp，剩余仍是 beta。
- 优先级 3：行业结构上，电子/有色金属的零配置与通信行业的个股选择是最大相对拖累；若继续因子研究，应区分“行业配置 beta”与“行业内选股 alpha”。
- 不建议：继续堆叠因子或微调执行参数来追逐 validation；这会把防御型 beta 的结构性拖累误诊为选股失效。

## 11. Gate、限制与口径

- Gate pass：`True`；failed：`[]`
- `source_hashes_verified`: `True`
- `all_curve_hashes_match`: `True`
- `no_new_manifests`: `True`
- `monthly_validation_complete`: `True`
- `up_down_groups_ge_30`: `True`
- `beta_regression_observations_ge_100`: `True`
- `decomposition_residual_le_2pp`: `True`
- `industry_coverage_ge_95pct`: `True`
- `standard_validation_not_applicable`: `True`
- `output_policy_safe`: `True`
- `diagnostic_only`: `True`
- `bh_admission`: `True`

### 已知限制

- R637A 是 attribution / derived_analysis_only 的纯历史归因，不是 project_formal、策略准入或前向 OOS。
- 固定 283 只当前 HS300 成分池存在幸存者偏差；历史 PIT 成分不是交易所 vintage，result 中 historical_pit_claim=false。
- manifest 不持久化逐日 equity_curve；R637A 用冻结 config 与冻结 prepared matrix 在内存中确定性重建曲线，并以冻结 curve_sha256 逐字节校验，9/9 必须匹配后才分析。重建不写新的 backtest manifest、不增 run_id、不改冻结结果。
- 指数收益使用本地 kline_index_enriched 的 000300.SH 日线；tree hash 已绑定。缺失或不一致的日期不填补、不外推。
- HS300 行业权重的本地可复现代理使用每日 HS300 成员等权（daily_snapshots × industry_history as-of）；不是官方自由流通市值权重，结论仅作行业结构诊断。
- 行业 PnL 贡献按 trade.pnl_amount / initial_capital 加总；它是交易实现金额归因，不是逐日复利归因，但与窗口总 PnL 精确闭合。
- beta/alpha 为日超额对 HS300 日收益的单因子 NW20 HAC OLS；不能证明因果，也不能排除遗漏变量、行业与风格共同暴露。
- 平均敞口、逐日起始敞口和 beta 分解口径已同时披露；不同口径的占比不可混用。
- validation 2025-10 只到 2025-10-13，是部分月份；所有月度表中已标注观测数。
- R635 static13_plus_ep_roe_pb 只作对照，不重新评估其 gate；R630/R635 原结论均保持原样。
- 不生成 active version、订单、纸面目标、生产启用、前向采集、同步、定时任务或任何网络请求。
